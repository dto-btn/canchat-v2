import time
import logging
import sys
import requests
import re
import tiktoken

import asyncio
from typing import Optional
import json
import inspect
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from uuid import uuid4

from bs4 import BeautifulSoup
from open_webui.models.message_metrics import MessageMetrics
from fastapi import Request

from starlette.responses import StreamingResponse


from open_webui.models.chats import Chats
from open_webui.models.users import Users
from open_webui.socket.main import (
    get_event_call,
    get_event_emitter,
    get_active_status_by_user_id,
)
from open_webui.routers.tasks import (
    generate_queries,
    generate_title,
    generate_image_prompt,
    generate_chat_tags,
)
from open_webui.routers.retrieval import process_web_search, SearchForm
from open_webui.routers.images import image_generations, GenerateImageForm


from open_webui.utils.webhook import post_webhook


from open_webui.models.users import UserModel
from open_webui.models.functions import Functions

from open_webui.retrieval.utils import get_sources_from_files


from open_webui.utils.chat import generate_chat_completion
from open_webui.utils.task import (
    get_task_model_id,
    rag_template,
    tools_function_calling_generation_template,
    extract_title_from_response,
    truncate_title_by_chars,
)

from open_webui.grounding.wiki_search_utils import get_wiki_search_grounder
from open_webui.utils.misc import (
    extract_openai_message_content,
    extract_openai_text_content,
    merge_reasoning_into_content,
    remove_details_with_reasoning,
    get_message_list,
    add_or_update_system_message,
    get_last_user_message,
    prepend_to_first_user_message_content,
)
from open_webui.utils.tools import get_tools_async
from open_webui.utils.plugin import load_function_module_by_id

from open_webui.config import (
    DEFAULT_TOOLS_FUNCTION_CALLING_PROMPT_TEMPLATE,
    RAG_CONTEXT_FALLBACK_MAX_TOKENS,
    RAG_CONTEXT_TOKEN_LIMIT_PERCENTAGE,
    TIKTOKEN_ENCODING_NAME,
)
from open_webui.env import (
    SRC_LOG_LEVELS,
    GLOBAL_LOG_LEVEL,
    ENABLE_REALTIME_CHAT_SAVE,
)
from open_webui.constants import TASKS

logging.basicConfig(stream=sys.stdout, level=GLOBAL_LOG_LEVEL)
log = logging.getLogger(__name__)
log.setLevel(SRC_LOG_LEVELS["MAIN"])


def estimate_token_count(text: str, encoding_name: str = "cl100k_base") -> int:
    """Estimate the number of tokens in a text string using tiktoken."""
    if not text:
        return 0
    enc = tiktoken.get_encoding(encoding_name)
    return len(enc.encode(text))


def truncate_to_token_limit(
    text: str, max_tokens: int, encoding_name: str = "cl100k_base"
) -> str:
    """Truncate text to fit within a token limit using tiktoken."""
    if not text or max_tokens <= 0:
        return ""
    enc = tiktoken.get_encoding(encoding_name)
    tokens = enc.encode(text)
    if len(tokens) <= max_tokens:
        return text
    return enc.decode(tokens[:max_tokens])


def sanitize_tool_ids_for_features(
    tool_ids: Optional[list], features: Optional[dict]
) -> Optional[list]:
    """
    Guardrail: web search or wiki grounding must not run with other tool calls.
    Ignore tool_ids when either feature is active.
    """
    if not tool_ids:
        return tool_ids

    if not features:
        return tool_ids

    if features.get("web_search") or features.get("wiki_grounding"):
        return None

    return tool_ids


def fetch_wikipedia_title_and_excerpt(url: str) -> tuple[str, str, int | None]:
    """
    Fetch the actual title and excerpt from a Wikipedia URL.
    Returns tuple of (title, excerpt, status_code) or falls back to original if fetch fails.
    """
    try:
        # Extract the page title from the URL
        if "/wiki/" not in url:
            return "", "", None

        page_title = url.split("/wiki/")[-1]

        # Determine language from URL
        if "fr.wikipedia.org" in url:
            api_url = f"https://fr.wikipedia.org/api/rest_v1/page/summary/{page_title}"
        elif "en.wikipedia.org" in url:
            api_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{page_title}"
        else:
            return "", "", None

        # Make request with timeout and proper headers
        headers = {
            "User-Agent": "CanChat/2.0 (https://github.com/dto-btn/canchat-v2; contact@example.com) requests/2.31.0",
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9,fr;q=0.8",
        }
        response = requests.get(api_url, timeout=3, headers=headers)
        if response.status_code == 200:
            data = response.json()
            title = data.get("title", "")
            extract = data.get("extract", "")
            return title, extract, response.status_code
        else:
            return "", "", response.status_code

    except Exception as e:
        log.warning(f"Error fetching Wikipedia summary for {url}: {e}")
        return "", "", None


def fetch_tbs_policy_title_and_excerpt(url: str) -> tuple[str, str, int | None]:
    """Fetch a French TBS policy title and excerpt for localized source previews."""
    if not isinstance(url, str):
        return "", "", None
    parsed_url = urlsplit(url)
    if (
        parsed_url.scheme != "https"
        or parsed_url.hostname != "www.tbs-sct.canada.ca"
        or parsed_url.path != "/pol/doc-fra.aspx"
    ):
        return "", "", None

    try:
        response = requests.get(
            url,
            timeout=3,
            headers={
                "User-Agent": "CanChat/2.0 (https://github.com/dto-btn/canchat-v2; contact@example.com) requests/2.31.0",
                "Accept": "text/html",
                "Accept-Language": "fr-CA,fr;q=0.9",
            },
        )
        if response.status_code != 200:
            return "", "", response.status_code

        soup = BeautifulSoup(response.text, "html.parser")
        title_tag = soup.find("h1")
        title = title_tag.get_text(" ", strip=True) if title_tag else ""
        content_area = soup.find("div", id="ps-doc") or soup.find("main")
        if content_area is None:
            return title, "", response.status_code

        for tag in content_area.find_all(
            ["script", "style", "nav", "header", "footer"]
        ):
            tag.decompose()
        excerpt = content_area.get_text(" ", strip=True)
        return title, excerpt, response.status_code
    except Exception as e:
        log.warning(f"Error fetching French TBS policy preview: {type(e).__name__}")
        return "", "", None


def detect_query_language(query: str) -> str:
    """
    Detect if a query is in French or English using the existing WikiSearchUtils.
    Returns 'fr' for French, 'en' for English.
    """
    if not query:
        return "en"

    # Use the existing wiki search grounder's language detection
    try:
        return get_wiki_search_grounder()._detect_language(query)
    except Exception as e:
        log.warning(f"Language detection failed, defaulting to English: {e}")
        return "en"


def convert_wikipedia_url_for_language(
    url: str, target_language: str
) -> tuple[str, str]:
    """
    Convert Wikipedia URL to target language if possible.
    Returns tuple of (converted_url, actual_language)
    """
    if not url or "wikipedia.org" not in url:
        return url, "en"

    # Convert English Wikipedia URL to French if target is French
    if target_language == "fr" and "en.wikipedia.org" in url:
        french_url = url.replace("en.wikipedia.org", "fr.wikipedia.org")
        return french_url, "fr"

    # If URL is already French, keep it
    if "fr.wikipedia.org" in url:
        return url, "fr"

    # For all other cases (including target_language == "en"), return as English
    return url, "en"


async def chat_completion_filter_functions_handler(request, body, model, extra_params):
    skip_files = None

    def get_filter_function_ids(model):
        def get_priority(function_id):
            function = Functions.get_function_by_id(function_id)
            if function is not None and hasattr(function, "valves"):
                # TODO: Fix FunctionModel
                return (function.valves if function.valves else {}).get("priority", 0)
            return 0

        filter_ids = [
            function.id for function in Functions.get_global_filter_functions()
        ]
        if "info" in model and "meta" in model["info"]:
            filter_ids.extend(model["info"]["meta"].get("filterIds", []))
            filter_ids = list(set(filter_ids))

        enabled_filter_ids = [
            function.id
            for function in Functions.get_functions_by_type("filter", active_only=True)
        ]

        filter_ids = [
            filter_id for filter_id in filter_ids if filter_id in enabled_filter_ids
        ]

        filter_ids.sort(key=get_priority)
        return filter_ids

    filter_ids = get_filter_function_ids(model)
    for filter_id in filter_ids:
        filter = Functions.get_function_by_id(filter_id)
        if not filter:
            continue

        if filter_id in request.app.state.FUNCTIONS:
            function_module = request.app.state.FUNCTIONS[filter_id]
        else:
            function_module, _, _ = load_function_module_by_id(filter_id)
            request.app.state.FUNCTIONS[filter_id] = function_module

        # Check if the function has a file_handler variable
        if hasattr(function_module, "file_handler"):
            skip_files = function_module.file_handler

        # Apply valves to the function
        if hasattr(function_module, "valves") and hasattr(function_module, "Valves"):
            valves = Functions.get_function_valves_by_id(filter_id)
            function_module.valves = function_module.Valves(
                **(valves if valves else {})
            )

        if hasattr(function_module, "inlet"):
            try:
                inlet = function_module.inlet

                # Create a dictionary of parameters to be passed to the function
                params = {"body": body} | {
                    k: v
                    for k, v in {
                        **extra_params,
                        "__model__": model,
                        "__id__": filter_id,
                    }.items()
                    if k in inspect.signature(inlet).parameters
                }

                if "__user__" in params and hasattr(function_module, "UserValves"):
                    try:
                        params["__user__"]["valves"] = function_module.UserValves(
                            **Functions.get_user_valves_by_id_and_user_id(
                                filter_id, params["__user__"]["id"]
                            )
                        )
                    except Exception as e:
                        print(e)

                if inspect.iscoroutinefunction(inlet):
                    body = await inlet(**params)
                else:
                    body = inlet(**params)

            except Exception as e:
                print(f"Error: {e}")
                raise e

    if skip_files and "files" in body.get("metadata", {}):
        del body["metadata"]["files"]

    return body, {}


async def chat_completion_tools_handler(
    request: Request, body: dict, user: UserModel, models, extra_params: dict
) -> tuple[dict, dict]:
    async def get_content_from_response(response) -> Optional[str]:
        content = None
        if hasattr(response, "body_iterator"):
            async for chunk in response.body_iterator:
                data = json.loads(chunk.decode("utf-8"))
                content = data["choices"][0]["message"]["content"]

            # Cleanup any remaining background tasks if necessary
            if response.background is not None:
                await response.background()
        else:
            content = response["choices"][0]["message"]["content"]
        return content

    def get_tools_function_calling_payload(messages, task_model_id, content):
        user_message = get_last_user_message(messages)
        history = "\n".join(
            f'{message["role"].upper()}: """{message["content"]}"""'
            for message in messages[::-1][:4]
        )

        prompt = f"History:\n{history}\nQuery: {user_message}"

        return {
            "model": task_model_id,
            "messages": [
                {"role": "system", "content": content},
                {"role": "user", "content": f"Query: {prompt}"},
            ],
            "stream": False,
            "metadata": {"task": str(TASKS.FUNCTION_CALLING)},
        }

    # If tool_ids field is present, call the functions
    metadata = body.get("metadata", {})

    tool_ids = metadata.get("tool_ids", None)
    log.debug(f"{tool_ids=}")
    if not tool_ids:
        return body, {}

    skip_files = False
    sources = []

    task_model_id = get_task_model_id(
        body["model"],
        request.app.state.config.TASK_MODEL,
        request.app.state.config.TASK_MODEL_EXTERNAL,
        models,
    )
    tools = await get_tools_async(
        request,
        tool_ids,
        user,
        {
            **extra_params,
            "__model__": models[task_model_id],
            "__messages__": body["messages"],
            "__files__": metadata.get("files", []),
        },
    )
    log.info(f"{tools=}")

    specs = [tool["spec"] for tool in tools.values()]
    tools_specs = json.dumps(specs)

    if request.app.state.config.TOOLS_FUNCTION_CALLING_PROMPT_TEMPLATE != "":
        template = request.app.state.config.TOOLS_FUNCTION_CALLING_PROMPT_TEMPLATE
    else:
        template = DEFAULT_TOOLS_FUNCTION_CALLING_PROMPT_TEMPLATE

    tools_function_calling_prompt = tools_function_calling_generation_template(
        template, tools_specs
    )
    log.info(f"{tools_function_calling_prompt=}")
    payload = get_tools_function_calling_payload(
        body["messages"], task_model_id, tools_function_calling_prompt
    )

    # Debug: Log the user query
    user_message = get_last_user_message(body["messages"])
    log.info("=== USER QUERY FOR FUNCTION CALLING ===")
    log.info(f"User query: {user_message}")
    log.info("======================================")

    try:
        response = await generate_chat_completion(request, form_data=payload, user=user)
        log.debug(f"{response=}")
        content = await get_content_from_response(response)
        log.info("=== FUNCTION CALLING RESPONSE ===")
        log.info(f"Model response for tool calling: {content}")
        log.info("==================================")

        if not content:
            return body, {}

        # Check if the response is an empty string (indicating no tools should be used)
        content_stripped = content.strip()
        if (
            content_stripped == '""'
            or content_stripped == ""
            or content_stripped.lower() in ["", '""', "no tools needed", "none"]
        ):
            log.debug("Model indicated no tools should be used")
            return body, {}

        try:
            # Parse multiple JSON objects from the response
            tool_calls = []

            log.info("=== PARSING TOOL CALLS ===")
            log.info(f"Raw content to parse: {repr(content)}")
            log.info("==========================")

            # First, try to parse as a single JSON array
            try:
                if content.strip().startswith("[") and content.strip().endswith("]"):
                    parsed_array = json.loads(content.strip())
                    log.debug(f"Parsed tool calls as JSON array: {parsed_array}")

                    # Handle case where array elements are JSON strings that need to be parsed again
                    tool_calls = []
                    for item in parsed_array:
                        if isinstance(item, str):
                            # Try to parse the string as JSON
                            try:
                                parsed_item = json.loads(item)
                                tool_calls.append(parsed_item)
                                log.debug(f"Parsed JSON string in array: {parsed_item}")
                            except json.JSONDecodeError:
                                log.warning(
                                    f"Failed to parse array item as JSON: {item}"
                                )
                        elif isinstance(item, dict):
                            # Already a dictionary, use as-is
                            tool_calls.append(item)
                        else:
                            log.warning(
                                f"Unexpected array item type: {type(item)}, value: {item}"
                            )
                else:
                    raise json.JSONDecodeError("Not a JSON array", content, 0)
            except json.JSONDecodeError:
                # If not a JSON array, try to parse multiple JSON objects separated by newlines
                lines = content.strip().split("\n")
                for line in lines:
                    line = line.strip()
                    if line and line.startswith("{") and line.endswith("}"):
                        try:
                            tool_call = json.loads(line)
                            tool_calls.append(tool_call)
                            log.debug(f"Parsed individual tool call: {tool_call}")
                        except json.JSONDecodeError as e:
                            log.warning(
                                f"Failed to parse line as JSON: {line}, error: {e}"
                            )
                            continue

                # If no valid tool calls found, try to find all JSON objects in the content
                if not tool_calls:
                    import re

                    # Find all JSON-like objects in the content
                    json_pattern = r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}"
                    json_matches = re.findall(json_pattern, content)

                    for match in json_matches:
                        try:
                            tool_call = json.loads(match)
                            if "name" in tool_call:  # Ensure it looks like a tool call
                                tool_calls.append(tool_call)
                                log.debug(f"Parsed tool call from regex: {tool_call}")
                        except json.JSONDecodeError:
                            continue

                # If still no valid tool calls found, try the old single JSON approach
                if not tool_calls:
                    json_start = content.find("{")
                    json_end = content.rfind("}") + 1

                    if json_start == -1 or json_end == 0:
                        log.debug(
                            "No JSON object found in response, treating as no tool usage"
                        )
                        return body, {}

                    json_content = content[json_start:json_end]
                    log.debug(f"Extracted JSON content: {json_content}")

                    try:
                        result = json.loads(json_content)
                        tool_calls = [result]
                    except json.JSONDecodeError as json_error:
                        log.error(f"JSON parsing failed for content: {json_content}")
                        log.error(f"JSON error: {json_error}")
                        log.error(f"Full response content: {repr(content)}")
                        # Try to find a more complete JSON object by looking for balanced braces
                        brace_count = 0
                        json_end_corrected = json_start
                        for i, char in enumerate(content[json_start:], json_start):
                            if char == "{":
                                brace_count += 1
                            elif char == "}":
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end_corrected = i + 1
                                    break

                        if json_end_corrected > json_start:
                            json_content = content[json_start:json_end_corrected]
                            log.debug(f"Trying corrected JSON content: {json_content}")
                            try:
                                result = json.loads(json_content)
                                tool_calls = [result]
                            except json.JSONDecodeError:
                                log.error(
                                    "Corrected JSON parsing also failed, treating as no tool usage"
                                )
                                return body, {}
                        else:
                            log.error(
                                "Could not find balanced JSON, treating as no tool usage"
                            )
                            return body, {}

            log.info("=== PARSED TOOL CALLS ===")
            log.info(f"Total tool calls extracted: {len(tool_calls)}")
            for i, call in enumerate(tool_calls):
                log.info(f"Tool call {i}: {call}")
            log.info("=========================")

            # Process all tool calls
            for tool_call in tool_calls:
                tool_function_name = tool_call.get("name", None)
                if not tool_function_name or tool_function_name not in tools:
                    log.debug(
                        f"Tool function '{tool_function_name}' not found in available tools"
                    )
                    continue

                tool_function_params = tool_call.get("parameters", {})
                log.info("=== TOOL CALL DEBUG ===")
                log.info(f"Tool: {tool_function_name}")
                log.info(f"Raw parameters from model: {tool_function_params}")
                log.info("=======================)")

                try:
                    # Get all parameters from the tool spec, not just required ones
                    all_params = (
                        tools[tool_function_name]
                        .get("spec", {})
                        .get("parameters", {})
                        .get("properties", {})
                    )
                    tool_function = tools[tool_function_name]["callable"]

                    # Filter to only include parameters that exist in the tool spec and are not None/null
                    filtered_params = {
                        k: v
                        for k, v in tool_function_params.items()
                        if k in all_params and v is not None and v != "null" and v != ""
                    }
                    log.info(f"Filtered parameters to pass to tool: {filtered_params}")
                    tool_output = await tool_function(**filtered_params)

                except Exception as e:
                    tool_output = str(e)

                if isinstance(tool_output, str):
                    log.info(
                        f"Tool {tool_function_name} output: {tool_output[:200]}..."
                    )  # Log first 200 chars
                    if tools[tool_function_name]["citation"]:
                        source_entry = {
                            "source": {
                                "name": f"TOOL:{tools[tool_function_name]['toolkit_id']}/{tool_function_name}"
                            },
                            "document": [tool_output],
                            "metadata": [
                                {
                                    "source": f"TOOL:{tools[tool_function_name]['toolkit_id']}/{tool_function_name}"
                                }
                            ],
                        }
                        sources.append(source_entry)
                        log.info(
                            f"Added source entry for {tool_function_name}: {source_entry['source']['name']}"
                        )
                    else:
                        sources.append(
                            {
                                "source": {},
                                "document": [tool_output],
                                "metadata": [
                                    {
                                        "source": f"TOOL:{tools[tool_function_name]['toolkit_id']}/{tool_function_name}"
                                    }
                                ],
                            }
                        )

                    if tools[tool_function_name]["file_handler"]:
                        skip_files = True

        except Exception as e:
            log.exception(f"Error: {e}")
            content = None
    except Exception as e:
        log.exception(f"Error: {e}")
        content = None

    log.debug(f"tool_contexts: {sources}")

    if skip_files and "files" in body.get("metadata", {}):
        del body["metadata"]["files"]

    return body, {"sources": sources}


async def chat_web_search_handler(
    request: Request, form_data: dict, extra_params: dict, user
):
    event_emitter = extra_params["__event_emitter__"]
    await event_emitter(
        {
            "type": "status",
            "data": {
                "action": "web_search",
                "description": "Generating search query",
                "done": False,
            },
        }
    )

    messages = form_data["messages"]
    user_message = get_last_user_message(messages)

    queries = []
    try:
        res = await generate_queries(
            request,
            {
                "model": form_data["model"],
                "messages": messages,
                "prompt": user_message,
                "type": "web_search",
            },
            user,
        )

        response = res["choices"][0]["message"]["content"]

        try:
            bracket_start = response.find("{")
            bracket_end = response.rfind("}") + 1

            if bracket_start == -1 or bracket_end == -1:
                raise Exception("No JSON object found in the response")

            response = response[bracket_start:bracket_end]
            queries = json.loads(response)
            queries = queries.get("queries", [])
        except Exception:
            queries = [response]

    except Exception as e:
        log.exception(e)
        queries = [user_message]

    if len(queries) == 0:
        await event_emitter(
            {
                "type": "status",
                "data": {
                    "action": "web_search",
                    "description": "No search query generated",
                    "done": True,
                },
            }
        )
        return form_data

    all_results = []

    searchQuery = queries[0]

    await event_emitter(
        {
            "type": "status",
            "data": {
                "action": "web_search",
                "description": 'Searching "{{searchQuery}}"',
                "query": searchQuery,
                "done": False,
            },
        }
    )

    terminal_status_sent = False

    try:
        results = await process_web_search(
            request,
            SearchForm(
                **{
                    "query": searchQuery,
                }
            ),
            user=user,
        )

        if results:
            all_results.append(results)
            files = form_data.get("files", [])

            if results.get("collection_name"):
                files.append(
                    {
                        "collection_name": results["collection_name"],
                        "name": searchQuery,
                        "type": "web_search",
                        "urls": results["filenames"],
                    }
                )
            elif results.get("docs"):
                files.append(
                    {
                        # "context": "full",
                        "docs": results.get("docs", []),
                        "name": searchQuery,
                        "type": "web_search",
                        "urls": results["filenames"],
                    }
                )
            form_data["files"] = files
        else:
            await event_emitter(
                {
                    "type": "status",
                    "data": {
                        "action": "web_search",
                        "description": 'No search results found for "{{searchQuery}}"',
                        "query": searchQuery,
                        "done": True,
                        "error": True,
                    },
                }
            )
            terminal_status_sent = True
    except Exception as e:
        log.exception(e)
        await event_emitter(
            {
                "type": "status",
                "data": {
                    "action": "web_search",
                    "description": 'Error searching "{{searchQuery}}"',
                    "query": searchQuery,
                    "done": True,
                    "error": True,
                },
            }
        )
        terminal_status_sent = True

    if all_results:
        urls = []
        for results in all_results:
            if "filenames" in results:
                urls.extend(results["filenames"])

        await event_emitter(
            {
                "type": "status",
                "data": {
                    "action": "web_search",
                    "description": 'Searched {{count}} sites for "{{searchQuery}}"',
                    "urls": urls,
                    "query": searchQuery,
                    "done": True,
                },
            }
        )
    elif not terminal_status_sent:
        await event_emitter(
            {
                "type": "status",
                "data": {
                    "action": "web_search",
                    "description": 'No search results found for "{{searchQuery}}"',
                    "query": searchQuery,
                    "done": True,
                    "error": True,
                },
            }
        )

    return form_data


async def chat_wiki_grounding_handler(
    request: Request,
    form_data: dict,
    extra_params: dict,
    user,
):
    """
    Wikipedia Knowledge Grounding Handler

    Augments LLM responses with current, factual information from txtai-wikipedia.
    Handles both English and French queries with context-aware analysis.

    Note: User session state (toggle) is already checked before this handler is called.
    This handler only needs to verify admin configuration.
    """
    __event_emitter__ = extra_params["__event_emitter__"]

    log.info("🔍 Wiki grounding handler called")

    # Check admin configuration first
    if not request.app.state.config.ENABLE_WIKIPEDIA_GROUNDING:
        log.debug("🔍 Wikipedia grounding disabled by admin, skipping")
        return form_data

    # Check user's personal setting (defaults to True if not set)
    user_grounding_enabled = True
    if user and hasattr(user, "settings") and user.settings:
        ui_settings = user.settings.ui if hasattr(user.settings, "ui") else {}
        user_grounding_enabled = ui_settings.get("wikipediaGrounding", True)

    if not user_grounding_enabled:
        log.debug("🔍 Wikipedia grounding disabled by user preference, skipping")
        return form_data

    # Get the user's message
    messages = form_data.get("messages", [])
    if not messages:
        log.info("🔍 No messages found, skipping grounding")
        return form_data

    # Get the last user message
    user_message = ""
    for message in reversed(messages):
        if message.get("role") == "user":
            user_message = message.get("content", "")
            break

    if not user_message:
        log.info("🔍 No user message found, skipping grounding")
        return form_data

    log.info(f"🔍 Processing user message for grounding: {user_message}")

    try:
        # Get temporal context to prioritize current information
        temporal_context = extra_params.get("temporal_context", {})
        current_year = temporal_context.get("current_year")
        current_date = temporal_context.get("current_date", "")

        # Pass temporal context to grounding system for dynamic enhancement
        # The grounding system will intelligently determine when to apply temporal context
        # based on query analysis and conversation context, not static keywords

        # Always use context-aware grounding (simplified from auto mode)
        log.info("🔍 Using context-aware grounding")
        grounding_data = await get_wiki_search_grounder().ground_query(
            user_message, request, user, messages
        )

        log.info(f"🔍 Grounding query result: {bool(grounding_data)}")

        if grounding_data:
            await __event_emitter__(
                {
                    "type": "status",
                    "data": {
                        "action": "wiki_grounding",
                        "description": "Gathering current factual information",
                        "done": False,
                    },
                }
            )

            # Format the grounding context
            grounding_context = get_wiki_search_grounder().format_grounding_context(
                grounding_data
            )
            log.debug(
                f"🔍 Generated grounding context length: {len(grounding_context)}"
            )
            log.debug(f"🔍 Grounding context preview: {grounding_context[:200]}...")

            # Add the grounding context to the system message or create one
            system_message_found = False
            for message in form_data["messages"]:
                if message.get("role") == "system":
                    # Append to existing system message
                    current_content = message.get("content", "")
                    message["content"] = current_content + "\n\n" + grounding_context
                    system_message_found = True
                    log.info("🔍 Added grounding to existing system message")
                    break

            if not system_message_found:
                # Create a new system message with grounding context
                grounding_system_message = {
                    "role": "system",
                    "content": grounding_context,
                }
                form_data["messages"].insert(0, grounding_system_message)
                log.info("🔍 Created new system message with grounding")

            # Detect user query language and convert Wikipedia URLs accordingly
            user_query = (
                form_data["messages"][-1]["content"] if form_data["messages"] else ""
            )
            detected_language = detect_query_language(user_query)

            # Emit completion status with source count for frontend
            sources_summary = []
            for source in grounding_data["grounding_data"]:
                original_url = source.get("url", "")
                # Preserve EKH page-ID URLs only when EKH provides their language.
                if source.get("source") == "ekh-tbs-policies":
                    converted_url = original_url
                    source_language = source.get("language") or detected_language
                elif (
                    isinstance(source.get("source"), str)
                    and source["source"].startswith("ekh-")
                    and source.get("language_specific_url")
                ):
                    converted_url, source_language = original_url, source["language"]
                else:
                    converted_url, source_language = convert_wikipedia_url_for_language(
                        original_url, detected_language
                    )

                if (
                    source.get("source") == "ekh-tbs-policies"
                    and source_language == "fr"
                ):
                    french_title, french_excerpt, _ = (
                        fetch_tbs_policy_title_and_excerpt(converted_url)
                    )
                    title = french_title or source.get("title", "")
                    preview = french_excerpt or source.get("content", "")
                    content = preview[:200] + "..." if len(preview) > 200 else preview
                    final_url = converted_url
                    final_language = "fr"
                    fallback_reason = None
                # If we converted to a French URL, try to fetch the French title and content
                elif source_language == "fr" and converted_url != original_url:
                    french_title, french_excerpt, status_code = (
                        fetch_wikipedia_title_and_excerpt(converted_url)
                    )
                    if french_title and french_excerpt:
                        # Successfully fetched French content
                        title = french_title
                        content = (
                            french_excerpt[:200] + "..."
                            if len(french_excerpt) > 200
                            else french_excerpt
                        )
                        final_url = converted_url
                        final_language = "fr"
                        fallback_reason = None
                    else:
                        # French page doesn't exist or failed to fetch - revert to English
                        if status_code is not None:
                            log.warning(
                                f"Failed to fetch the FR Wikipedia summary for {converted_url} reverting to EN: {status_code}"
                            )
                        title = source.get("title", "")
                        content = (
                            source.get("content", "")[:200] + "..."
                            if len(source.get("content", "")) > 200
                            else source.get("content", "")
                        )
                        final_url = original_url  # Revert to English URL
                        final_language = "en"  # Show English indicator
                        fallback_reason = "french_equivalent_not_found"
                else:
                    # Use original English content
                    title = source.get("title", "")
                    content = (
                        source.get("content", "")[:200] + "..."
                        if len(source.get("content", "")) > 200
                        else source.get("content", "")
                    )
                    final_url = converted_url
                    final_language = source_language
                    fallback_reason = None

                # Use reranked score as primary score if available, otherwise original score
                primary_score = (
                    source.get("rerank_score")
                    if source.get("rerank_score") is not None
                    else source.get("score", 0)
                )

                source_data = {
                    "title": title,
                    "content": content,
                    "url": final_url,
                    "score": primary_score,  # This is what frontend displays as relevance
                    "language": final_language,
                    "source": source.get("source"),
                }

                # Add reranking information if available
                if source.get("rerank_score") is not None:
                    source_data["rerank_score"] = source.get("rerank_score")
                    source_data["original_score"] = source.get("original_score")
                    source_data["rerank_position"] = source.get("rerank_position", 0)
                    source_data["enhanced_by_reranker"] = True

                    # Calculate improvement for user transparency
                    original_score = source.get("original_score", 0)
                    rerank_score = source.get("rerank_score", 0)
                    improvement = rerank_score - original_score
                    source_data["ranking_improvement"] = improvement
                    source_data["improvement_percentage"] = (
                        (improvement / max(original_score, 0.001)) * 100
                        if original_score > 0
                        else 0
                    )
                else:
                    source_data["enhanced_by_reranker"] = False

                # Add context enhancement information if available
                if grounding_data.get("context_metadata", {}).get("is_context_aware"):
                    source_data["context_enhanced"] = True
                    source_data["context_entities"] = grounding_data.get(
                        "context_metadata", {}
                    ).get("context_entities", [])
                else:
                    source_data["context_enhanced"] = False

                # Add fallback reason if applicable
                if fallback_reason:
                    source_data["fallback_reason"] = fallback_reason

                sources_summary.append(source_data)

            # Generate enhanced description showing improvements
            description_parts = ["Enhanced with current information"]

            # Check if reranking was applied
            has_reranking = any(
                source.get("rerank_score") is not None
                for source in grounding_data["grounding_data"]
            )
            if has_reranking:
                # Calculate average improvement
                improvements = []
                for source in grounding_data["grounding_data"]:
                    if (
                        source.get("rerank_score") is not None
                        and source.get("original_score") is not None
                    ):
                        improvement = source.get("rerank_score") - source.get(
                            "original_score"
                        )
                        improvements.append(improvement)

                if improvements:
                    avg_improvement = sum(improvements) / len(improvements)
                    if avg_improvement > 0.05:  # Significant improvement
                        description_parts.append(
                            f"Results optimized by semantic ranking (+{avg_improvement:.2f} avg relevance)"
                        )
                    else:
                        description_parts.append(
                            "Results optimized by semantic ranking"
                        )

            # Check if context enhancement was applied
            is_context_aware = grounding_data.get("context_metadata", {}).get(
                "is_context_aware", False
            )
            if is_context_aware:
                enhanced_entities = grounding_data.get("context_metadata", {}).get(
                    "context_entities", []
                )
                entity_count = len(enhanced_entities)
                if entity_count > 0:
                    description_parts.append(
                        f"Query enhanced with {entity_count} context entities"
                    )
                else:
                    description_parts.append("Query enhanced with conversation context")

            enhanced_description = " • ".join(description_parts)

            await __event_emitter__(
                {
                    "type": "status",
                    "data": {
                        "action": "wiki_grounding",
                        "description": enhanced_description,
                        "count": len(grounding_data["grounding_data"]),
                        "sources": sources_summary,
                        "has_reranking": has_reranking,
                        "is_context_aware": is_context_aware,
                        "done": True,
                    },
                }
            )

    except Exception as e:
        log.error(f"Error in wiki grounding handler: {e}")
        # Don't emit error status as this shouldn't break the chat flow
        pass

    return form_data


async def chat_image_generation_handler(
    request: Request, form_data: dict, extra_params: dict, user
):
    __event_emitter__ = extra_params["__event_emitter__"]
    await __event_emitter__(
        {
            "type": "status",
            "data": {"description": "Generating an image", "done": False},
        }
    )

    messages = form_data["messages"]
    user_message = get_last_user_message(messages)

    prompt = user_message
    negative_prompt = ""

    if request.app.state.config.ENABLE_IMAGE_PROMPT_GENERATION:
        try:
            res = await generate_image_prompt(
                request,
                {
                    "model": form_data["model"],
                    "messages": messages,
                },
                user,
            )

            response = res["choices"][0]["message"]["content"]

            try:
                bracket_start = response.find("{")
                bracket_end = response.rfind("}") + 1

                if bracket_start == -1 or bracket_end == -1:
                    raise Exception("No JSON object found in the response")

                response = response[bracket_start:bracket_end]
                response = json.loads(response)
                prompt = response.get("prompt", [])
            except Exception:
                prompt = user_message

        except Exception as e:
            log.exception(e)
            prompt = user_message

    system_message_content = ""

    try:
        images = await image_generations(
            request=request,
            form_data=GenerateImageForm(**{"prompt": prompt}),
            user=user,
        )

        await __event_emitter__(
            {
                "type": "status",
                "data": {"description": "Generated an image", "done": True},
            }
        )

        for image in images:
            await __event_emitter__(
                {
                    "type": "message",
                    "data": {"content": f"![Generated Image]({image['url']})\n"},
                }
            )

        system_message_content = "<context>User is shown the generated image, tell the user that the image has been generated</context>"
    except Exception as e:
        log.exception(e)
        await __event_emitter__(
            {
                "type": "status",
                "data": {
                    "description": "An error occured while generating an image",
                    "done": True,
                },
            }
        )

        system_message_content = "<context>Unable to generate an image, tell the user that an error occured</context>"

    if system_message_content:
        form_data["messages"] = add_or_update_system_message(
            system_message_content, form_data["messages"]
        )

    return form_data


async def chat_completion_files_handler(
    request: Request, body: dict, user: UserModel
) -> tuple[dict, dict[str, list]]:
    sources = []

    if files := body.get("metadata", {}).get("files", None):
        try:
            queries_response = await generate_queries(
                request,
                {
                    "model": body["model"],
                    "messages": body["messages"],
                    "type": "retrieval",
                },
                user,
            )
            queries_response = queries_response["choices"][0]["message"]["content"]

            try:
                bracket_start = queries_response.find("{")
                bracket_end = queries_response.rfind("}") + 1

                if bracket_start == -1 or bracket_end == -1:
                    raise Exception("No JSON object found in the response")

                queries_response = queries_response[bracket_start:bracket_end]
                queries_response = json.loads(queries_response)
            except Exception:
                queries_response = {"queries": [queries_response]}

            queries = queries_response.get("queries", [])
        except Exception:
            queries = []

        if len(queries) == 0:
            queries = [get_last_user_message(body["messages"])]

        try:
            sources = await get_sources_from_files(
                request=request,
                files=files,
                queries=queries,
                embedding_function=request.app.state.EMBEDDING_FUNCTION,
                k=request.app.state.config.TOP_K,
                reranking_function=request.app.state.rf,
                r=request.app.state.config.RELEVANCE_THRESHOLD,
                hybrid_search=request.app.state.config.ENABLE_RAG_HYBRID_SEARCH,
                full_context=request.app.state.config.RAG_FULL_CONTEXT,
            )
        except Exception as e:
            log.exception(e)

        log.debug(f"[chat_completion_file_handler] rag contexts sources: {sources}")

    return body, {"sources": sources}


def apply_params_to_form_data(form_data, model):
    params = form_data.pop("params", {})
    if model.get("ollama"):
        form_data["options"] = params

        if "format" in params:
            form_data["format"] = params["format"]

        if "keep_alive" in params:
            form_data["keep_alive"] = params["keep_alive"]
    else:
        if "seed" in params:
            form_data["seed"] = params["seed"]

        if "stop" in params:
            form_data["stop"] = params["stop"]

        if "temperature" in params:
            form_data["temperature"] = params["temperature"]

        if "top_p" in params:
            form_data["top_p"] = params["top_p"]

        if "frequency_penalty" in params:
            form_data["frequency_penalty"] = params["frequency_penalty"]

        if "reasoning_effort" in params:
            form_data["reasoning_effort"] = params["reasoning_effort"]

    return form_data


async def process_chat_payload(request, form_data, metadata, user, model):
    form_data = apply_params_to_form_data(form_data, model)
    log.debug(f"form_data: {form_data}")

    event_emitter = get_event_emitter(metadata)
    event_call = get_event_call(metadata)

    # Create temporal context early for use in grounding features
    user_timezone = "America/Toronto"  # Default fallback for Canadian users

    if user and hasattr(user, "settings") and user.settings:
        # UserSettings is a Pydantic model with extra="allow"
        # We can access timezone as an attribute or via model_dump()
        user_timezone = getattr(user.settings, "timezone", "America/Toronto")

    try:
        timezone = ZoneInfo(user_timezone)
    except Exception:
        # If user's timezone is invalid, fallback to Eastern Time (Toronto)
        timezone = ZoneInfo("America/Toronto")
        user_timezone = "America/Toronto"

    now = datetime.now(timezone)
    current_datetime = now.strftime("%A, %B %d, %Y at %I:%M %p %Z")
    current_weekday = now.strftime("%A")
    current_date = now.strftime("%B %d, %Y")
    current_year = now.strftime("%Y")

    # Create temporal context for grounding - this helps prioritize current information
    temporal_context = {
        "current_date": current_date,
        "current_year": int(current_year),
        "current_datetime": current_datetime,
        "current_weekday": current_weekday,
        "user_timezone": user_timezone,
        "iso_date": now.isoformat(),
        "timestamp": now.timestamp(),
    }

    time_context = (
        f"IMPORTANT: The current date is {current_date} ({current_year}). "
        f"Today is {current_weekday}, {current_date}. "
        f"The current time is {now.strftime('%I:%M %p %Z')}. "
        f"User timezone: {user_timezone}. "
        f"When asked about the current date, time, or day, always use this information: "
        f"Date: {current_date}, Day: {current_weekday}, Time: {now.strftime('%I:%M %p %Z')}."
    )

    # Add time information to system message
    messages = form_data.get("messages", [])
    if messages and messages[0].get("role") == "system":
        # Update existing system message
        messages[0]["content"] = f"{time_context}\n\n{messages[0]['content']}"
    else:
        # Insert new system message at beginning
        messages.insert(0, {"role": "system", "content": time_context})

    form_data["messages"] = messages

    extra_params = {
        "__event_emitter__": event_emitter,
        "__event_call__": event_call,
        "__user__": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
        },
        "__metadata__": metadata,
        "__request__": request,
    }

    # Initialize events to store additional event to be sent to the client
    # Initialize contexts and citation
    models = request.app.state.MODELS

    events = []
    sources = []

    user_message = get_last_user_message(form_data["messages"])

    model_knowledge = model.get("info", {}).get("meta", {}).get("knowledge", False)

    if model_knowledge:
        await event_emitter(
            {
                "type": "status",
                "data": {
                    "action": "knowledge_search",
                    "query": user_message,
                    "done": False,
                },
            }
        )

        knowledge_files = []
        for item in model_knowledge:
            if item.get("collection_name"):
                knowledge_files.append(
                    {
                        "id": item.get("collection_name"),
                        "name": item.get("name"),
                        "legacy": True,
                    }
                )
            elif item.get("collection_names"):
                knowledge_files.append(
                    {
                        "name": item.get("name"),
                        "type": "collection",
                        "collection_names": item.get("collection_names"),
                        "legacy": True,
                    }
                )
            else:
                knowledge_files.append(item)

        files = form_data.get("files", [])
        files.extend(knowledge_files)
        form_data["files"] = files

    features = form_data.pop("features", None)
    # Sanitize tool_ids to ensure web_search/wiki_grounding do not run with tool calls
    original_tool_ids = form_data.get("tool_ids")
    form_data["tool_ids"] = sanitize_tool_ids_for_features(original_tool_ids, features)

    if original_tool_ids and not form_data.get("tool_ids"):
        log.info(
            "Ignoring tool_ids because exclusive feature mode is active "
            "(web_search/wiki_grounding)."
        )

    if features:
        if "web_search" in features and features["web_search"]:
            form_data = await chat_web_search_handler(
                request, form_data, extra_params, user
            )

        if "wiki_grounding" in features and features["wiki_grounding"]:
            # Pass temporal context to wiki grounding for current information prioritization
            extra_params["temporal_context"] = temporal_context
            form_data = await chat_wiki_grounding_handler(
                request, form_data, extra_params, user
            )

        if "image_generation" in features and features["image_generation"]:
            form_data = await chat_image_generation_handler(
                request, form_data, extra_params, user
            )

    try:
        form_data, flags = await chat_completion_filter_functions_handler(
            request, form_data, model, extra_params
        )
    except Exception as e:
        raise Exception(f"Error: {e}")

    tool_ids = form_data.pop("tool_ids", None)
    files = form_data.pop("files", None)
    # Remove files duplicates
    if files:
        files = list({json.dumps(f, sort_keys=True): f for f in files}.values())

    metadata = {
        **metadata,
        "tool_ids": tool_ids,
        "files": files,
    }
    form_data["metadata"] = metadata

    try:
        form_data, flags = await chat_completion_tools_handler(
            request, form_data, user, models, extra_params
        )
        sources.extend(flags.get("sources", []))
    except Exception as e:
        log.exception(e)

    try:
        form_data, flags = await chat_completion_files_handler(request, form_data, user)
        sources.extend(flags.get("sources", []))
    except Exception as e:
        log.exception(e)

    # If context is not empty, insert it into the messages
    if len(sources) > 0:
        context_string = ""
        for source_idx, source in enumerate(sources):
            source_id = source.get("source", {}).get("name", "")

            if "document" in source:
                for doc_idx, doc_context in enumerate(source["document"]):
                    metadata = source.get("metadata")
                    doc_source_id = None

                    if metadata:
                        doc_source_id = metadata[doc_idx].get("source", source_id)

                    if source_id:
                        context_string += f"<source><source_id>{doc_source_id if doc_source_id is not None else source_id}</source_id><source_context>{doc_context}</source_context></source>\n"
                    else:
                        # If there is no source_id, then do not include the source_id tag
                        context_string += f"<source><source_context>{doc_context}</source_context></source>\n"

        context_string = context_string.strip()
        log.debug(f"Generated context string length: {len(context_string)}")
        log.debug(f"Context string preview: {context_string[:500]}...")

        # Truncate context if it exceeds token limit to prevent blowing context window
        fallback_max_tokens = RAG_CONTEXT_FALLBACK_MAX_TOKENS.value
        encoding_name = TIKTOKEN_ENCODING_NAME.value
        context_limit_pct = float(RAG_CONTEXT_TOKEN_LIMIT_PERCENTAGE.value)

        # Dynamically determine the effective limit based on model context window
        model_context_length = model.get("context_length", 0)
        log.debug(
            f"[MODEL INFO]: model_id={model.get('id')}, context_length={model_context_length}"
        )

        if model_context_length and model_context_length > 0:
            # Use the configured percentage of the model's context window for RAG context
            max_context_tokens = int(model_context_length * context_limit_pct)
            log.debug(
                f"Model context: {model_context_length} tokens, "
                f"{context_limit_pct*100:.0f}% = {max_context_tokens} tokens"
            )
        else:
            # No model context_length available, fall back to admin-configured limit
            max_context_tokens = fallback_max_tokens
            log.debug(
                f"Model context window unknown, using fallback limit: {max_context_tokens} tokens"
            )

        estimated_tokens = estimate_token_count(context_string, encoding_name)

        if estimated_tokens > max_context_tokens:

            # Calculate available character budget for truncation
            truncation_notice = f"\n[RAG context truncated from {estimated_tokens} to ~{max_context_tokens} tokens]"
            notice_tokens = estimate_token_count(truncation_notice, encoding_name)
            target_tokens = max_context_tokens - notice_tokens

            # Use tiktoken to truncate precisely at the token boundary
            truncated_context = truncate_to_token_limit(
                context_string, target_tokens, encoding_name
            )

            # Try to truncate at the last complete </source> tag for clean XML
            last_source_end = truncated_context.rfind("</source>")
            if last_source_end > 0:
                truncated_context = truncated_context[
                    : last_source_end + len("</source>")
                ]

            context_string = truncated_context + truncation_notice

            # Notify the client that the context was truncated
            await event_emitter(
                {
                    "type": "status",
                    "data": {
                        "action": "rag_context_truncated",
                        "description": "Some content was trimmed to fit the model's limit.",
                        "done": True,
                    },
                }
            )

        if (
            log.isEnabledFor(logging.DEBUG)
            and sources
            and any(
                "TOOL:" in source.get("source", {}).get("name", "")
                for source in sources
            )
        ):
            log.debug("=== COMPLETE TOOL CONTEXT DEBUG ===")
            log.debug(f"Full context string: {context_string}")
            log.debug("=== END COMPLETE TOOL CONTEXT DEBUG ===")

        prompt = get_last_user_message(form_data["messages"])

        if prompt is None:
            raise Exception("No user message found")
        if (
            request.app.state.config.RELEVANCE_THRESHOLD == 0
            and context_string.strip() == ""
        ):
            log.debug(
                "With a 0 relevancy threshold for RAG, the context cannot be empty"
            )

        # Workaround for Ollama 2.0+ system prompt issue
        # TODO: replace with add_or_update_system_message
        rag_content = rag_template(
            request.app.state.config.RAG_TEMPLATE, context_string, prompt
        )
        log.debug(f"RAG template content length: {len(rag_content)}")
        log.debug(f"RAG template preview: {rag_content[:500]}...")

        if model["owned_by"] == "ollama":
            form_data["messages"] = prepend_to_first_user_message_content(
                rag_content,
                form_data["messages"],
            )
        else:
            form_data["messages"] = add_or_update_system_message(
                rag_content,
                form_data["messages"],
            )

        # if log level is debug, log the messages being sent to the model
        if log.isEnabledFor(logging.DEBUG):
            # Log the final messages to see what gets sent to the model
            log.debug(f"Final messages count: {len(form_data['messages'])}")
            for idx, msg in enumerate(form_data["messages"]):
                log.debug(
                    f"Message {idx} ({msg['role']}): {msg['content'][:300]}..."
                )  # Log first 300 chars

    # If there are citations, add them to the data_items
    sources = [source for source in sources if source.get("source", {}).get("name", "")]

    if len(sources) > 0:
        events.append({"sources": sources})

    if model_knowledge:
        await event_emitter(
            {
                "type": "status",
                "data": {
                    "action": "knowledge_search",
                    "query": user_message,
                    "done": True,
                    "hidden": True,
                },
            }
        )

    return form_data, events


EMPTY_RESPONSE_MESSAGE = "No answer was returned. Try enabling Web Search."


def get_empty_response_error(content: Optional[str]) -> Optional[dict]:
    """Return an error payload when content has no answer text besides reasoning."""
    if remove_details_with_reasoning(content or "").strip():
        return None
    return {"type": "empty_response", "message": EMPTY_RESPONSE_MESSAGE}


def get_provider_error_message(error) -> str:
    """Read the message from a string, {detail}, {message} or nested provider error."""
    if isinstance(error, dict):
        nested = error.get("detail") or error.get("error") or error.get("message")
        return get_provider_error_message(nested) if nested else json.dumps(error)
    return str(error)


async def process_chat_response(
    request, response, form_data, user, events, metadata, tasks
):
    def log_empty_response(finish_reason, tool_calls):
        log.warning(
            "Empty chat response: model=%r finish_reason=%r tool_calls=%r",
            metadata.get("selected_model_id") or form_data.get("model"),
            finish_reason,
            tool_calls,
        )

    async def report_provider_error(error):
        error_message = get_provider_error_message(error)
        log.error(
            "Chat provider error: model=%r error=%r",
            metadata.get("selected_model_id") or form_data.get("model"),
            error_message,
        )
        Chats.upsert_message_to_chat_by_id_and_message_id(
            metadata["chat_id"],
            metadata["message_id"],
            {"error": {"content": error_message}},
        )
        await event_emitter({"type": "chat:completion", "data": {"error": error}})

    async def background_tasks_handler():
        message_map = Chats.get_messages_by_chat_id(metadata["chat_id"])
        message = message_map.get(metadata["message_id"]) if message_map else None

        if message:
            messages = get_message_list(message_map, message.get("id"))

            if tasks:
                if TASKS.TITLE_GENERATION in tasks:
                    if tasks[TASKS.TITLE_GENERATION]:
                        res = await generate_title(
                            request,
                            {
                                "model": message["model"],
                                "messages": messages,
                                "chat_id": metadata["chat_id"],
                            },
                            user,
                        )

                        if res and isinstance(res, dict):
                            title = extract_title_from_response(res)

                            if not title:
                                # Fallback: use first message or default
                                title = messages[0].get("content", "New Chat")
                            else:
                                # Truncate title to reasonable length (max 50 characters)
                                title = truncate_title_by_chars(title, max_chars=50)

                            Chats.update_chat_title_by_id(metadata["chat_id"], title)

                            await event_emitter(
                                {
                                    "type": "chat:title",
                                    "data": title,
                                }
                            )
                    elif len(messages) == 2:
                        title = messages[0].get("content", "New Chat")

                        Chats.update_chat_title_by_id(metadata["chat_id"], title)

                        await event_emitter(
                            {
                                "type": "chat:title",
                                "data": message.get("content", "New Chat"),
                            }
                        )

                if TASKS.TAGS_GENERATION in tasks and tasks[TASKS.TAGS_GENERATION]:
                    res = await generate_chat_tags(
                        request,
                        {
                            "model": message["model"],
                            "messages": messages,
                            "chat_id": metadata["chat_id"],
                        },
                        user,
                    )

                    if res and isinstance(res, dict):
                        if len(res.get("choices", [])) == 1:
                            tags_string = (
                                res.get("choices", [])[0]
                                .get("message", {})
                                .get("content")
                                or ""
                            )
                        else:
                            tags_string = ""

                        tags_string = tags_string[
                            tags_string.find("{") : tags_string.rfind("}") + 1
                        ]

                        try:
                            tags = json.loads(tags_string).get("tags", [])
                            Chats.update_chat_tags_by_id(
                                metadata["chat_id"], tags, user
                            )

                            await event_emitter(
                                {
                                    "type": "chat:tags",
                                    "data": tags,
                                }
                            )
                        except Exception:
                            pass

    event_emitter = None
    if (
        "session_id" in metadata
        and metadata["session_id"]
        and "chat_id" in metadata
        and metadata["chat_id"]
        and "message_id" in metadata
        and metadata["message_id"]
    ):
        event_emitter = get_event_emitter(metadata)

    if not isinstance(response, StreamingResponse):
        if event_emitter:
            if "selected_model_id" in response:
                Chats.upsert_message_to_chat_by_id_and_message_id(
                    metadata["chat_id"],
                    metadata["message_id"],
                    {
                        "selectedModelId": response["selected_model_id"],
                    },
                )

            choices = response.get("choices") or [{}]
            message = choices[0].get("message") or {}
            content = (
                extract_openai_message_content(message, include_reasoning=True) or ""
            )
            provider_error = response.get("error")
            empty_error = None

            if provider_error:
                await report_provider_error(provider_error)
            else:
                empty_error = get_empty_response_error(content)

            if empty_error:
                log_empty_response(
                    choices[0].get("finish_reason"),
                    [
                        {
                            "type": tool_call.get("type"),
                            "name": (tool_call.get("function") or {}).get("name"),
                        }
                        for tool_call in message.get("tool_calls") or []
                    ],
                )
            elif content:
                message["content"] = content

                await event_emitter(
                    {
                        "type": "chat:completion",
                        "data": response,
                    }
                )

            title = Chats.get_chat_title_by_id(metadata["chat_id"])
            data = {"done": True, "content": content, "title": title}
            message_update = {"content": content}
            if empty_error:
                data["error"] = empty_error
                message_update["error"] = {
                    "type": empty_error["type"],
                    "content": empty_error["message"],
                }

            await event_emitter({"type": "chat:completion", "data": data})

            # Save message in the database
            Chats.upsert_message_to_chat_by_id_and_message_id(
                metadata["chat_id"],
                metadata["message_id"],
                message_update,
            )

            # Send a webhook notification if the user is not active
            if get_active_status_by_user_id(user.id) is None:
                webhook_url = Users.get_user_webhook_url_by_id(user.id)
                if webhook_url:
                    post_webhook(
                        webhook_url,
                        f"{title} - {request.app.state.config.WEBUI_URL}/c/{metadata['chat_id']}\n\n{content}",
                        {
                            "action": "chat",
                            "message": content,
                            "title": title,
                            "url": f"{request.app.state.config.WEBUI_URL}/c/{metadata['chat_id']}",
                        },
                    )

            # Send sources events after completion is done
            for event in events:
                if "sources" in event:
                    await event_emitter(
                        {
                            "type": "chat:completion",
                            "data": event,
                        }
                    )

                    # Save sources in the database
                    Chats.upsert_message_to_chat_by_id_and_message_id(
                        metadata["chat_id"],
                        metadata["message_id"],
                        {
                            **event,
                        },
                    )

            await background_tasks_handler()

            # Record metrics for non-streaming response
            model_used = (
                response.get("model")
                or metadata.get("selected_model_id")
                or form_data.get("model")
                or "unknown"
            )

            # Use actual usage data if available, otherwise use minimal estimated values
            if "usage" in response:
                usage_data = response["usage"]
            else:
                # Record the prompt even without usage data using 0 values to indicate missing data
                usage_data = {
                    "completion_tokens": 0,  # 0 to indicate no usage data was available
                    "prompt_tokens": 0,  # 0 to indicate no usage data was available
                    "total_tokens": 0,
                }

            MessageMetrics.insert_new_metrics(
                user,
                model_used,
                usage_data,
                metadata.get("chat_id"),
            )

            return response
        else:
            return response

    if not any(
        content_type in response.headers["Content-Type"]
        for content_type in ["text/event-stream", "application/x-ndjson"]
    ):
        return response

    if event_emitter:
        # Handle as a background task
        task_id = None

        async def post_response_handler(response, events):
            message = Chats.get_message_by_id_and_message_id(
                metadata["chat_id"], metadata["message_id"]
            )
            content = message.get("content", "") if message else ""
            if message and message.get("error"):
                # Continuing a failed response: drop the previous error
                Chats.upsert_message_to_chat_by_id_and_message_id(
                    metadata["chat_id"],
                    metadata["message_id"],
                    {"error": None},
                )
            raw_content = remove_details_with_reasoning(content)
            inline_completed_content = ""
            inline_rendered_content = raw_content

            # Track if metrics have been recorded during streaming
            metrics_recorded = False

            try:
                # Separate sources events from other events
                sources_events = []
                other_events = []

                for event in events:
                    if "sources" in event:
                        sources_events.append(event)
                    else:
                        other_events.append(event)

                # Process non-sources events first
                for event in other_events:
                    await event_emitter(
                        {
                            "type": "chat:completion",
                            "data": event,
                        }
                    )

                    # Save message in the database
                    Chats.upsert_message_to_chat_by_id_and_message_id(
                        metadata["chat_id"],
                        metadata["message_id"],
                        {
                            **event,
                        },
                    )

                # We might want to disable this by default
                detect_reasoning = True
                reasoning_tags = ["think", "reason", "reasoning", "thought", "Thought"]
                current_tag = None

                reasoning_start_time = None

                reasoning_content = ""
                ongoing_content = ""
                separate_reasoning_start_time = None
                separate_reasoning_duration = None
                separate_reasoning_content = ""
                finish_reason = None
                tool_calls = {}
                upstream_error = False

                async for line in response.body_iterator:
                    line = line.decode("utf-8") if isinstance(line, bytes) else line
                    data = line

                    # Skip empty lines
                    if not data.strip():
                        continue

                    # "data:" is the prefix for each event
                    if not data.startswith("data:"):
                        continue

                    # Remove the prefix
                    data = data[len("data:") :].strip()

                    try:
                        data = json.loads(data)

                        if data.get("error"):
                            upstream_error = True
                            await report_provider_error(data["error"])
                            continue

                        if "usage" in data:
                            model_used = (
                                data.get("model")
                                or metadata.get("selected_model_id")
                                or form_data.get("model")
                                or "unknown"
                            )
                            MessageMetrics.insert_new_metrics(
                                user,
                                model_used,
                                data["usage"],
                                metadata.get("chat_id"),
                            )
                            metrics_recorded = True

                        if "selected_model_id" in data:
                            Chats.upsert_message_to_chat_by_id_and_message_id(
                                metadata["chat_id"],
                                metadata["message_id"],
                                {
                                    "selectedModelId": data["selected_model_id"],
                                },
                            )
                        elif data.get("choices"):
                            choice = data["choices"][0]
                            if choice.get("finish_reason") is not None:
                                finish_reason = choice["finish_reason"]
                            delta = choice.get("delta") or {}
                            for tool_call in delta.get("tool_calls") or []:
                                index = tool_call.get("index", 0)
                                summary = tool_calls.setdefault(
                                    index, {"type": None, "name": ""}
                                )
                                if tool_call.get("type"):
                                    summary["type"] = tool_call["type"]
                                function = tool_call.get("function") or {}
                                if function.get("name"):
                                    summary["name"] += function["name"]
                            value = extract_openai_text_content(delta.get("content"))
                            separate_reasoning_value = extract_openai_text_content(
                                delta.get("reasoning_content")
                            )
                            content_updated = False

                            if separate_reasoning_value:
                                if separate_reasoning_start_time is None:
                                    separate_reasoning_start_time = time.time()
                                separate_reasoning_content += separate_reasoning_value
                                content_updated = True

                            if value:
                                if reasoning_start_time is not None:
                                    reasoning_content += value
                                else:
                                    raw_content += value

                                if detect_reasoning and reasoning_start_time is None:
                                    for tag in reasoning_tags:
                                        start_tag = f"<{tag}>\n"
                                        # Some models omit the newline, so accept a
                                        # bare <think> only where the text begins
                                        if (
                                            tag == "think"
                                            and raw_content.lstrip().startswith(
                                                "<think>"
                                            )
                                        ):
                                            start_tag = "<think>"
                                        if start_tag in raw_content:
                                            before, reasoning_content = (
                                                raw_content.split(start_tag, 1)
                                            )
                                            ongoing_content = (
                                                f"{inline_completed_content}{before}"
                                            )
                                            raw_content = ""
                                            reasoning_start_time = time.time()
                                            current_tag = tag
                                            break

                                if reasoning_start_time is not None:
                                    end_tag = f"</{current_tag}>"
                                    if end_tag in reasoning_content:
                                        reasoning_duration = int(
                                            time.time() - reasoning_start_time
                                        )
                                        reasoning_content, raw_content = (
                                            reasoning_content.split(end_tag, 1)
                                        )
                                        raw_content = raw_content.removeprefix("\n")
                                        inline_completed_content = (
                                            f"{ongoing_content}"
                                            f"{merge_reasoning_into_content('', reasoning_content, done=True, duration=reasoning_duration)}"
                                        )
                                        inline_rendered_content = (
                                            f"{inline_completed_content}{raw_content}"
                                        )
                                        reasoning_start_time = None
                                    else:
                                        inline_rendered_content = (
                                            f"{ongoing_content}"
                                            f"{merge_reasoning_into_content('', reasoning_content, done=False)}"
                                        )
                                else:
                                    inline_rendered_content = (
                                        f"{inline_completed_content}{raw_content}"
                                    )

                                content_updated = True

                            if content_updated:
                                content = merge_reasoning_into_content(
                                    inline_rendered_content,
                                    separate_reasoning_content,
                                    done=separate_reasoning_duration is not None,
                                    duration=separate_reasoning_duration,
                                )

                                if ENABLE_REALTIME_CHAT_SAVE:
                                    Chats.upsert_message_to_chat_by_id_and_message_id(
                                        metadata["chat_id"],
                                        metadata["message_id"],
                                        {
                                            "content": content,
                                        },
                                    )
                                else:
                                    data = {
                                        "content": content,
                                    }

                        await event_emitter(
                            {
                                "type": "chat:completion",
                                "data": data,
                            }
                        )
                    except Exception:
                        done = "data: [DONE]" in line
                        if done:
                            pass
                        else:
                            continue

                inline_reasoning_open = reasoning_start_time is not None
                if inline_reasoning_open:
                    inline_rendered_content = (
                        f"{ongoing_content}"
                        f"{merge_reasoning_into_content('', reasoning_content, done=True, duration=int(time.time() - reasoning_start_time))}"
                    )

                if separate_reasoning_start_time is not None:
                    separate_reasoning_duration = int(
                        time.time() - separate_reasoning_start_time
                    )

                if inline_reasoning_open or separate_reasoning_content:
                    content = merge_reasoning_into_content(
                        inline_rendered_content,
                        separate_reasoning_content,
                        done=True,
                        duration=separate_reasoning_duration,
                    )

                    if ENABLE_REALTIME_CHAT_SAVE:
                        Chats.upsert_message_to_chat_by_id_and_message_id(
                            metadata["chat_id"],
                            metadata["message_id"],
                            {
                                "content": content,
                            },
                        )

                title = Chats.get_chat_title_by_id(metadata["chat_id"])
                data = {"done": True, "content": content, "title": title}

                message_update = {"content": content}
                empty_error = (
                    None if upstream_error else get_empty_response_error(content)
                )
                if empty_error:
                    log_empty_response(finish_reason, tool_calls)
                    data["error"] = empty_error
                    message_update["error"] = {
                        "type": empty_error["type"],
                        "content": empty_error["message"],
                    }

                if not ENABLE_REALTIME_CHAT_SAVE or empty_error:
                    # Save message in the database
                    Chats.upsert_message_to_chat_by_id_and_message_id(
                        metadata["chat_id"],
                        metadata["message_id"],
                        message_update,
                    )

                # Send a webhook notification if the user is not active
                if get_active_status_by_user_id(user.id) is None:
                    webhook_url = Users.get_user_webhook_url_by_id(user.id)
                    if webhook_url:
                        post_webhook(
                            webhook_url,
                            f"{title} - {request.app.state.config.WEBUI_URL}/c/{metadata['chat_id']}\n\n{content}",
                            {
                                "action": "chat",
                                "message": content,
                                "title": title,
                                "url": f"{request.app.state.config.WEBUI_URL}/c/{metadata['chat_id']}",
                            },
                        )

                await event_emitter(
                    {
                        "type": "chat:completion",
                        "data": data,
                    }
                )

                # Send sources events after completion is done
                for event in sources_events:
                    await event_emitter(
                        {
                            "type": "chat:completion",
                            "data": event,
                        }
                    )

                    # Save sources in the database
                    Chats.upsert_message_to_chat_by_id_and_message_id(
                        metadata["chat_id"],
                        metadata["message_id"],
                        {
                            **event,
                        },
                    )

                # Record metrics as fallback if not captured during streaming
                if not metrics_recorded:
                    model_used = (
                        metadata.get("selected_model_id")
                        or form_data.get("model")
                        or "unknown"
                    )
                    # Use 0 values when usage data wasn't in the stream to clearly identify missing data
                    fallback_usage = {
                        "completion_tokens": 0,  # 0 to indicate no usage data was available
                        "prompt_tokens": 0,  # 0 to indicate no usage data was available
                        "total_tokens": 0,
                    }
                    MessageMetrics.insert_new_metrics(
                        user,
                        model_used,
                        fallback_usage,
                        metadata.get("chat_id"),
                    )

                await background_tasks_handler()
            except asyncio.CancelledError:
                await event_emitter({"type": "task-cancelled"})

                if not ENABLE_REALTIME_CHAT_SAVE:
                    # Save message in the database
                    Chats.upsert_message_to_chat_by_id_and_message_id(
                        metadata["chat_id"],
                        metadata["message_id"],
                        {
                            "content": content,
                        },
                    )

            if response.background is not None:
                await response.background()

        task_id, _ = await request.app.state.stream_task_manager.create(
            post_response_handler(response, events),
            metadata={
                "chat_id": metadata.get("chat_id"),
                "message_id": metadata.get("message_id"),
                "session_id": metadata.get("session_id"),
                "user_id": metadata.get("user_id"),
            },
        )
        return {"status": True, "task_id": task_id}

    else:
        # Fallback to the original response
        async def stream_wrapper(original_generator, events):
            def wrap_item(item):
                return f"data: {item}\n\n"

            # Separate sources events from other events
            sources_events = []
            other_events = []

            for event in events:
                if "sources" in event:
                    sources_events.append(event)
                else:
                    other_events.append(event)

            # Send non-sources events first
            for event in other_events:
                yield wrap_item(json.dumps(event))

            # Stream the original response
            async for data in original_generator:
                yield data

            # Send sources events after completion
            for event in sources_events:
                yield wrap_item(json.dumps(event))

        return StreamingResponse(
            stream_wrapper(response.body_iterator, events),
            headers=dict(response.headers),
            background=response.background,
        )
