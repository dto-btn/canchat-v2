import asyncio
import json
import sys
import types
from types import SimpleNamespace

import pytest
from starlette.responses import StreamingResponse

sys.modules.setdefault("uvicorn", types.ModuleType("uvicorn"))

retrieval_router = types.ModuleType("open_webui.routers.retrieval")


async def _unused_process_web_search(*args, **kwargs):
    return None


class _UnusedSearchForm:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


retrieval_router.process_web_search = _unused_process_web_search
retrieval_router.SearchForm = _UnusedSearchForm
sys.modules.setdefault("open_webui.routers.retrieval", retrieval_router)

retrieval_utils = types.ModuleType("open_webui.retrieval.utils")


async def _unused_get_sources_from_files(*args, **kwargs):
    return []


retrieval_utils.get_sources_from_files = _unused_get_sources_from_files
sys.modules.setdefault("open_webui.retrieval.utils", retrieval_utils)

from open_webui.utils import middleware

EMPTY_MESSAGE = "No answer was returned. Try enabling Web Search."


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def _run_response(
    monkeypatch,
    chunks=(),
    realtime_save=True,
    response=None,
    initial_message=None,
    tasks=None,
):
    """Process streamed chunks, or a non-streamed response dict when one is given."""
    saved_contents = []
    emitted_events = []
    message_state = {"content": "", **(initial_message or {})}
    created_task = None

    async def fake_event_emitter(event):
        emitted_events.append(event)

    def fake_get_event_emitter(_metadata):
        return fake_event_emitter

    def fake_upsert(_chat_id, _message_id, message):
        message_state.update(message)
        if "content" in message:
            saved_contents.append(message["content"])
        return SimpleNamespace(chat={"history": {"messages": {}}})

    def fake_get_message(_chat_id, _message_id):
        return dict(message_state)

    async def fake_create_task(coroutine, metadata=None):
        nonlocal created_task
        created_task = asyncio.create_task(coroutine)
        return ("task-id", created_task)

    stream_task_manager = SimpleNamespace(create=fake_create_task)

    async def fake_stream():
        for chunk in chunks:
            yield f"data: {json.dumps(chunk)}\n\n".encode("utf-8")

        yield b"data: [DONE]\n\n"

    monkeypatch.setattr(middleware, "get_event_emitter", fake_get_event_emitter)
    monkeypatch.setattr(middleware, "ENABLE_REALTIME_CHAT_SAVE", realtime_save)
    monkeypatch.setattr(
        middleware, "get_active_status_by_user_id", lambda _user_id: True
    )
    monkeypatch.setattr(
        middleware.Chats,
        "upsert_message_to_chat_by_id_and_message_id",
        fake_upsert,
    )
    monkeypatch.setattr(
        middleware.Chats,
        "get_message_by_id_and_message_id",
        fake_get_message,
    )
    monkeypatch.setattr(
        middleware.Chats, "get_chat_title_by_id", lambda _chat_id: "Chat"
    )
    monkeypatch.setattr(
        middleware.Chats,
        "get_messages_by_chat_id",
        lambda _chat_id: {
            "message-1": {
                "id": "message-1",
                "parentId": None,
                "model": "test-model",
                **message_state,
            }
        },
    )
    monkeypatch.setattr(
        middleware.MessageMetrics,
        "insert_new_metrics",
        lambda *args, **kwargs: None,
    )

    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                config=SimpleNamespace(WEBUI_URL="http://localhost:3000"),
                stream_task_manager=stream_task_manager,
            )
        )
    )
    user = SimpleNamespace(id="user-1")
    form_data = {"model": "test-model"}
    metadata = {
        "session_id": "session-1",
        "chat_id": "chat-1",
        "message_id": "message-1",
    }
    streamed = response is None
    if streamed:
        response = StreamingResponse(fake_stream(), media_type="text/event-stream")

    result = await middleware.process_chat_response(
        request,
        response,
        form_data,
        user,
        events=[],
        metadata=metadata,
        tasks=tasks,
    )

    if streamed:
        assert result == {"status": True, "task_id": "task-id"}
        assert created_task is not None
        await created_task

    return saved_contents, emitted_events, message_state


@pytest.mark.anyio
async def test_interleaved_reasoning_stays_in_progress_until_stream_done(monkeypatch):
    """Keeps interleaved reasoning_content marked in-progress until the stream completes."""
    saved_contents, emitted_events, _ = await _run_response(
        monkeypatch,
        [
            {"choices": [{"delta": {"reasoning_content": "Plan step 1"}}]},
            {"choices": [{"delta": {"content": "Answer starts"}}]},
            {"choices": [{"delta": {"reasoning_content": "Plan step 2"}}]},
        ],
    )

    assert len(saved_contents) >= 3
    assert 'done="false"' in saved_contents[0]
    assert all('done="true"' not in content for content in saved_contents[:-1])
    assert 'done="true"' in saved_contents[-1]
    assert "Plan step 2" in saved_contents[-1]
    assert emitted_events[-1]["data"]["done"] is True


@pytest.mark.anyio
async def test_reasoning_only_stream_persists_completed_block_at_end(monkeypatch):
    """Persists a completed reasoning block at stream end when no answer text is emitted."""
    saved_contents, emitted_events, _ = await _run_response(
        monkeypatch,
        [
            {"choices": [{"delta": {"reasoning_content": "Plan step 1"}}]},
            {"choices": [{"delta": {"reasoning_content": "Plan step 2"}}]},
        ],
    )

    assert len(saved_contents) >= 2
    assert 'done="false"' in saved_contents[0]
    assert 'done="true"' in saved_contents[-1]
    assert "Plan step 1Plan step 2" in saved_contents[-1]
    assert emitted_events[-1]["data"]["done"] is True


@pytest.mark.anyio
async def test_reasoning_and_answer_text_are_preserved_in_final_save(monkeypatch):
    """Keeps the final answer text alongside the completed reasoning block in the saved message."""
    saved_contents, _, _ = await _run_response(
        monkeypatch,
        [
            {"choices": [{"delta": {"reasoning_content": "Plan step 1"}}]},
            {"choices": [{"delta": {"content": "Answer starts"}}]},
            {"choices": [{"delta": {"content": " and ends"}}]},
        ],
    )

    assert 'done="true"' in saved_contents[-1]
    assert saved_contents[-1].endswith("Answer starts and ends")


@pytest.mark.anyio
async def test_inline_think_stream_becomes_completed_and_keeps_answer_text(monkeypatch):
    """Converts inline <think> streaming content into a completed reasoning block with the answer text preserved."""
    saved_contents, emitted_events, _ = await _run_response(
        monkeypatch,
        [
            {"choices": [{"delta": {"content": "<think>\nPlan step 1"}}]},
            {"choices": [{"delta": {"content": "Plan step 2"}}]},
            {"choices": [{"delta": {"content": "</think>\n"}}]},
            {"choices": [{"delta": {"content": "Answer starts"}}]},
        ],
    )

    assert 'done="false"' in saved_contents[0]
    assert 'done="true"' in saved_contents[-1]
    assert "Plan step 1" in saved_contents[-1]
    assert "Plan step 2" in saved_contents[-1]
    assert saved_contents[-1].endswith("Answer starts")
    assert emitted_events[-1]["data"]["done"] is True


@pytest.mark.anyio
@pytest.mark.parametrize("realtime_save", [True, False])
async def test_empty_answer_reports_and_persists_error(
    monkeypatch, caplog, realtime_save
):
    saved_contents, events, message = await _run_response(
        monkeypatch,
        [
            {"choices": [{"delta": {"reasoning_content": "Searching"}}]},
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "type": "function",
                                    "function": {
                                        "name": "web_",
                                        "arguments": "private query",
                                    },
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [{"index": 0, "function": {"name": "search"}}]
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            },
        ],
        realtime_save=realtime_save,
    )

    assert "Searching" in saved_contents[-1]
    assert message["error"] == {"type": "empty_response", "content": EMPTY_MESSAGE}
    assert events[-1]["data"]["error"] == {
        "type": "empty_response",
        "message": EMPTY_MESSAGE,
    }
    assert events[-1]["data"]["done"] is True
    assert "tool_calls" in caplog.text
    assert "web_search" in caplog.text
    assert "private query" not in caplog.text


@pytest.mark.anyio
@pytest.mark.parametrize("content", ["", "  ", "<think>\nplan</think>\n"])
async def test_empty_or_reasoning_only_answer_is_not_success(monkeypatch, content):
    _, events, message = await _run_response(
        monkeypatch,
        [{"choices": [{"delta": {"content": content}, "finish_reason": "stop"}]}],
    )

    assert message["error"]["content"] == EMPTY_MESSAGE
    assert events[-1]["data"]["done"] is True


@pytest.mark.anyio
async def test_empty_stream_and_length_finish_reason(monkeypatch, caplog):
    _, events, message = await _run_response(
        monkeypatch, [{"choices": [{"delta": {}, "finish_reason": "length"}]}]
    )

    assert message["error"]["content"] == EMPTY_MESSAGE
    assert events[-1]["data"]["done"] is True
    assert "length" in caplog.text


@pytest.mark.anyio
async def test_normal_answer_has_no_empty_response_error(monkeypatch):
    _, events, message = await _run_response(
        monkeypatch,
        [{"choices": [{"delta": {"content": "Answer"}, "finish_reason": "stop"}]}],
    )

    assert message["content"] == "Answer"
    assert "error" not in message
    assert "error" not in events[-1]["data"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "parts",
    [
        ["<think>\nplan</think>\nAnswer"],
        ["<think>\nplan", "</think>", "Answer"],
        ["<think>\nplan</thi", "nk>Answer"],
        ["<think>", "plan</think>Answer"],
        ["<thi", "nk>plan</think>\n", "Answer"],
    ],
)
async def test_inline_reasoning_does_not_hide_the_answer(monkeypatch, parts):
    _, _, message = await _run_response(
        monkeypatch, [{"choices": [{"delta": {"content": part}}]} for part in parts]
    )

    reasoning, answer = message["content"].split("</details>\n")
    assert 'done="true"' in reasoning
    assert "> plan" in reasoning
    assert "think>" not in message["content"]
    assert answer.strip() == "Answer"
    assert "error" not in message


@pytest.mark.anyio
async def test_think_tag_mentioned_in_an_answer_stays_as_text(monkeypatch):
    answer = "Use the <think>plan</think> tag."
    _, _, message = await _run_response(
        monkeypatch, [{"choices": [{"delta": {"content": answer}}]}]
    )

    assert message["content"] == answer
    assert "error" not in message


@pytest.mark.anyio
@pytest.mark.parametrize("realtime_save", [True, False])
async def test_unclosed_inline_reasoning_is_finished_and_reported(
    monkeypatch, realtime_save
):
    _, _, message = await _run_response(
        monkeypatch,
        [{"choices": [{"delta": {"content": "<think>\nplan"}}]}],
        realtime_save=realtime_save,
    )

    assert 'done="true"' in message["content"]
    assert message["error"]["type"] == "empty_response"


@pytest.mark.anyio
@pytest.mark.parametrize("realtime_save", [True, False])
@pytest.mark.parametrize(
    "error",
    ["boom", {"message": "boom"}, {"detail": "boom"}, {"error": {"message": "boom"}}],
)
async def test_provider_error_is_saved_with_partial_answer(
    monkeypatch, caplog, realtime_save, error
):
    _, events, message = await _run_response(
        monkeypatch,
        [{"choices": [{"delta": {"content": "Partial"}}]}, {"error": error}],
        realtime_save=realtime_save,
    )

    assert message["content"] == "Partial"
    assert message["error"] == {"content": "boom"}
    assert [e["data"]["error"] for e in events if "error" in e["data"]] == [error]
    assert "Chat provider error" in caplog.text


@pytest.mark.anyio
async def test_provider_error_without_answer_is_not_reported_as_empty(monkeypatch):
    _, _, message = await _run_response(monkeypatch, [{"error": {"message": "boom"}}])

    assert message["error"] == {"content": "boom"}


@pytest.mark.anyio
async def test_continuing_an_empty_response_clears_its_error(monkeypatch):
    _, _, message = await _run_response(
        monkeypatch,
        [{"choices": [{"delta": {"content": "Answer"}}]}],
        initial_message={"error": {"type": "empty_response"}},
    )

    assert message["content"] == "Answer"
    assert message["error"] is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    "reply", [{"content": None}, {"content": "", "reasoning_content": "plan"}]
)
async def test_non_streamed_empty_answer_reports_error(monkeypatch, caplog, reply):
    _, events, message = await _run_response(
        monkeypatch,
        response={"choices": [{"message": reply, "finish_reason": "length"}]},
    )

    assert message["error"] == {"type": "empty_response", "content": EMPTY_MESSAGE}
    assert events[-1]["data"]["done"] is True
    assert events[-1]["data"]["error"]["type"] == "empty_response"
    assert "length" in caplog.text


@pytest.mark.anyio
async def test_non_streamed_answer_is_unchanged(monkeypatch):
    _, events, message = await _run_response(
        monkeypatch, response={"choices": [{"message": {"content": "Answer"}}]}
    )

    assert message == {"content": "Answer"}
    assert events[-1]["data"] == {"done": True, "content": "Answer", "title": "Chat"}


@pytest.mark.anyio
async def test_non_streamed_provider_error_is_saved(monkeypatch):
    _, events, message = await _run_response(
        monkeypatch, response={"error": {"detail": "boom"}}
    )

    assert message["error"] == {"content": "boom"}
    assert events[-1]["data"]["done"] is True


@pytest.mark.anyio
async def test_empty_tag_generation_does_not_fail_the_response(monkeypatch):
    empty_reply = {"choices": [{"message": {"content": None}}]}

    async def fake_generate_chat_tags(*args):
        return empty_reply

    monkeypatch.setattr(middleware, "generate_chat_tags", fake_generate_chat_tags)

    _, _, message = await _run_response(
        monkeypatch,
        response=empty_reply,
        tasks={middleware.TASKS.TAGS_GENERATION: True},
    )

    assert message["error"]["type"] == "empty_response"
