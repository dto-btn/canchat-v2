import asyncio
import base64
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from azure.communication.email.aio import EmailClient
from azure.core.exceptions import HttpResponseError
from azure.core.rest import HttpRequest
from jinja2 import Environment, FileSystemLoader, select_autoescape
from redis.exceptions import RedisError
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)

from open_webui.config import (
    AZURE_EMAIL_CONNECTION_STRING,
    EMAIL_SENDER_ADDRESS,
    EMAIL_SUPPORT_RECIPIENTS,
)
from open_webui.env import REDIS_URL, SRC_LOG_LEVELS
from open_webui.models.users import UserModel
from open_webui.utils.auth import get_verified_user
from open_webui.utils.redis_rate_limit import RedisRateLimiter

log = logging.getLogger(__name__)
log.setLevel(SRC_LOG_LEVELS["EMAIL"])

router = APIRouter()

EMAIL_TEMPLATES_DIR = Path(__file__).parent.parent / "templates" / "email"

# Autoescape covers the .html template, so user input can't inject markup.
templates = Environment(
    loader=FileSystemLoader(EMAIL_TEMPLATES_DIR),
    autoescape=select_autoescape(["html"]),
)

# The logo goes in as an inline attachment the HTML references by cid:.
# Outlook blocks data: URIs and asks before loading remote images.
LOGO_CID = "canchat-logo"
LOGO_PATH = EMAIL_TEMPLATES_DIR / "canchat-logo.png"

# Limit raw reads as well as the final serialized request.
MAX_ATTACHMENT_BYTES = 7 * 1024 * 1024
MAX_EMAIL_MESSAGE_BYTES = 10_000_000
# Matches MAX_FILES in IssueModal.svelte and SuggestionModal.svelte.
MAX_FILES = 3
# Per text field; keeps the message well under the 10 MB limit and stops abuse.
MAX_TEXT_LENGTH = 20_000
EMAIL_POLLING_INTERVAL_SECONDS = 1
EMAIL_SEND_TIMEOUT_SECONDS = 60

# Issue reports and suggestions share one per-user budget, which protects the
# support inbox and the Azure sending quota from a user submitting in a loop.
email_rate_limiter = RedisRateLimiter(
    REDIS_URL,
    "support-email",
    limit=5,
    window_seconds=60 * 60,
    grace_seconds=EMAIL_SEND_TIMEOUT_SECONDS,
)

# The forms only accept images. The filename and content type are whatever the
# client sends, so the type is decided from the file's leading bytes instead.
# SVG is deliberately excluded: it can carry scripts.
IMAGE_SIGNATURES = [
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
]


############################
# Helpers
############################


@lru_cache(maxsize=1)
def get_logo_attachment() -> Optional[dict]:
    """The logo as an inline attachment, or None if the file can't be read.

    Loaded on first use rather than at import, so a missing logo only drops
    the logo from emails instead of stopping the backend from starting.
    """
    try:
        content = LOGO_PATH.read_bytes()
    except OSError as e:
        log.warning(f"Email logo unavailable, sending without it: {e}")
        return None
    return {
        "name": "canchat-logo.png",
        "contentType": "image/png",
        "contentInBase64": base64.b64encode(content).decode("utf-8"),
        "contentId": LOGO_CID,
    }


def build_email_body(
    title: str, subject: str, submitted_by: str, sections: List[tuple]
) -> tuple:
    """Render the plain-text and HTML bodies from (label, value) pairs.

    The submitter's address is rendered as a mailto link with a reply
    subject already filled in.
    """
    context = {
        "title": title,
        "subject": subject,
        "submitted_by": submitted_by,
        "sections": sections,
        "logo_cid": LOGO_CID if get_logo_attachment() else None,
    }
    plain_text = templates.get_template("form_submission.txt").render(context)
    html_body = templates.get_template("form_submission.html").render(context)
    return plain_text, html_body


def detect_image_type(content: bytes) -> Optional[str]:
    """Return the image MIME type from the file's leading bytes, or None."""
    for signature, content_type in IMAGE_SIGNATURES:
        if content.startswith(signature):
            return content_type
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def safe_filename(filename: Optional[str], index: int) -> str:
    """Drop any path and control characters from a client-supplied filename."""
    name = Path((filename or "").replace("\\", "/")).name
    name = "".join(char for char in name if char.isprintable()).strip()
    return name[:255] or f"attachment-{index}"


async def build_attachments(
    files: Optional[List[UploadFile]],
) -> tuple:
    """Return (attachments, omitted file names).

    Rejects the submission (400) if there are more than MAX_FILES files or any
    file is not a supported image. Azure Communication Services rejects a whole
    message over 10 MB (base64 included), so files that would push past the
    budget are left out rather than failing the submission.
    """
    files = files or []
    if len(files) > MAX_FILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can only upload up to {MAX_FILES} files.",
        )

    attachments = []
    omitted = []
    total_bytes = 0

    for index, file in enumerate(files, start=1):
        name = safe_filename(file.filename, index)
        await file.seek(0)
        # Read at most one byte past the budget so an oversized upload is
        # never loaded into memory in full.
        content = await file.read(MAX_ATTACHMENT_BYTES + 1)

        if not content:
            log.warning(f"Skipping empty file: {name}")
            continue

        content_type = detect_image_type(content)
        if content_type is None:
            log.warning(f"Rejected attachment {name}: not a supported image")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only PNG, JPEG, GIF and WebP images can be attached.",
            )

        if total_bytes + len(content) > MAX_ATTACHMENT_BYTES:
            log.warning(f"Omitting attachment {name}: over the email size limit")
            omitted.append(name)
            continue

        total_bytes += len(content)
        attachments.append(
            {
                "name": name,
                "contentType": content_type,
                "contentInBase64": base64.b64encode(content).decode("utf-8"),
            }
        )

    return attachments, omitted


def omitted_section(omitted: List[str]) -> List[tuple]:
    if not omitted:
        return []
    return [
        (
            "Attachments omitted (too large to email)",
            "\n".join(omitted),
        )
    ]


async def send_email(
    subject: str,
    title: str,
    sections: List[tuple],
    reply_to: str,
    attachments: List[dict],
    omitted: List[str],
    reservation: "EmailReservation",
) -> tuple[Optional[str], List[str]]:
    """Send an email and return its Azure message id and omitted filenames."""
    if not (
        AZURE_EMAIL_CONNECTION_STRING
        and EMAIL_SENDER_ADDRESS
        and EMAIL_SUPPORT_RECIPIENTS
    ):
        log.error("Email service is not configured")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email service is not configured.",
        )

    attachments = attachments.copy()
    omitted = omitted.copy()
    while True:
        plain_text, html_body = build_email_body(
            title, subject, reply_to, [*sections, *omitted_section(omitted)]
        )
        message = {
            "senderAddress": EMAIL_SENDER_ADDRESS,
            "recipients": {
                "to": [{"address": address} for address in EMAIL_SUPPORT_RECIPIENTS]
            },
            "replyTo": [{"address": reply_to}],
            "content": {
                "subject": subject,
                "plainText": plain_text,
                "html": html_body,
            },
            "attachments": [
                *filter(None, [get_logo_attachment()]),
                *attachments,
            ],
        }
        # HttpRequest uses the same Azure Core JSON serialization as begin_send.
        serialized = HttpRequest("POST", "https://localhost", json=message).body
        if len(serialized.encode("utf-8")) <= MAX_EMAIL_MESSAGE_BYTES:
            break
        if not attachments:
            log.warning("Email request exceeds the size limit without user attachments")
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Email message exceeds the size limit.",
            )
        name = attachments.pop()["name"]
        log.warning(f"Omitting attachment {name}: over the email size limit")
        omitted.append(name)

    try:
        async with EmailClient.from_connection_string(
            AZURE_EMAIL_CONNECTION_STRING
        ) as client:
            # The SDK polls every 30s by default; poll faster and cap the total wait.
            async with asyncio.timeout(EMAIL_SEND_TIMEOUT_SECONDS):
                await reservation.start_send()
                poller = await client.begin_send(
                    message, polling_interval=EMAIL_POLLING_INTERVAL_SECONDS
                )
                result = await poller.result()
    except asyncio.TimeoutError:
        log.error("Timed out waiting for the email send to complete")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Timed out sending email.",
        )
    except HttpResponseError as e:
        # The poller raises (rather than returning status "Failed") when the
        # service rejects the message or the operation fails.
        log.error(f"Email send failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to send email.",
        )

    if result.get("status") != "Succeeded":
        if result.get("status") == "Failed":
            reservation.definitely_failed = True
        log.error(f"Email send failed: {result.get('error')}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to send email.",
        )

    return result.get("id"), omitted


@dataclass
class EmailReservation:
    user: UserModel
    limiter: RedisRateLimiter
    token: str
    send_started: bool = False
    definitely_failed: bool = False

    async def start_send(self):
        # Mark uncertain before the Redis call so cancellation cannot release it.
        self.send_started = True
        try:
            active = await self.limiter.start_send(self.user.id, self.token)
        except (RedisError, ValueError):
            log.exception("Email rate limiter unavailable before send")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Email service is temporarily unavailable.",
            )
        if not active:
            log.error("Email rate limit reservation expired before send")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Email service is temporarily unavailable.",
            )


async def rate_limited_user(user=Depends(get_verified_user)):
    """The signed-in user, once they are within their email budget."""
    limiter = email_rate_limiter
    try:
        retry_after, token = await limiter.reserve(user.id)
    except (RedisError, ValueError):
        log.exception("Email rate limiter unavailable")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email service is temporarily unavailable.",
        )
    if retry_after is not None:
        log.warning(f"Email rate limit reached for user {user.id}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="You've sent too many reports. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    assert token is not None
    reservation = EmailReservation(user, limiter, token)
    try:
        yield reservation
    except BaseException:
        if not reservation.send_started or reservation.definitely_failed:
            try:
                await limiter.release(user.id, token)
            except (RedisError, ValueError):
                log.exception("Could not release email rate limit reservation")
        raise


async def submit_form(
    title: str,
    reservation: EmailReservation,
    sections: List[tuple],
    files: Optional[List[UploadFile]],
):
    kind = title.lower()
    log.info("Processing %s submission", kind)

    try:
        # Always use the signed-in user's address for replies.
        submitter = reservation.user.email
        attachments, omitted = await build_attachments(files)
        message_id, omitted = await send_email(
            subject=f"CANCHAT {title} - {submitter}",
            title=title,
            sections=sections,
            reply_to=submitter,
            attachments=attachments,
            omitted=omitted,
            reservation=reservation,
        )

        log.info("%s sent: %s", title, message_id)
        return {
            "success": True,
            "messageId": message_id,
            "omittedAttachments": omitted,
        }
    except HTTPException:
        raise
    except Exception:
        log.exception("Unexpected error while sending %s", kind)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while processing your request.",
        )


############################
# Report Issue
############################


@router.post("/issue")
async def report_issue(
    description: str = Form(..., max_length=MAX_TEXT_LENGTH),
    stepsToReproduce: str = Form(..., max_length=MAX_TEXT_LENGTH),
    files: Optional[List[UploadFile]] = File(None),
    reservation=Depends(rate_limited_user),
):
    return await submit_form(
        title="Issue Report",
        reservation=reservation,
        sections=[
            ("Description", description),
            ("Steps to Reproduce", stepsToReproduce),
        ],
        files=files,
    )


############################
# Submit Suggestion
############################


@router.post("/suggestion")
async def submit_suggestion(
    description: str = Form(..., max_length=MAX_TEXT_LENGTH),
    files: Optional[List[UploadFile]] = File(None),
    reservation=Depends(rate_limited_user),
):
    return await submit_form(
        title="Suggestion",
        reservation=reservation,
        sections=[("Suggestion", description)],
        files=files,
    )
