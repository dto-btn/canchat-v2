"""
Unit tests for the email router (/api/v1/email/issue and /api/v1/email/suggestion).

The router is mounted on a minimal FastAPI app, the signed-in user is faked by
overriding get_current_user (so the real get_verified_user role check still
runs), and the Azure EmailClient is replaced with a fake that records the
message instead of sending it. No database, network or Azure account is used.
"""

import asyncio
import base64
import json
import os
import uuid
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from azure.communication.email.aio import EmailClient as AzureEmailClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import HttpResponseError
from azure.core.pipeline.transport import AsyncHttpTransport
from azure.core.rest import HttpRequest
from bs4 import BeautifulSoup
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.asyncio import Redis

from open_webui.routers import email as email_router
from open_webui.utils.auth import get_current_user
from open_webui.utils.redis_rate_limit import RedisRateLimiter

SUPPORT_INBOX = "support@example.gc.ca"
SENDER = "DoNotReply@example.azurecomm.net"
SUBMITTER = "jane.doe@example.gc.ca"

# Minimal files that start with each image type's signature bytes.
PNG = b"\x89PNG\r\n\x1a\n" + b"png-data"
JPEG = b"\xff\xd8\xff\xe0" + b"jpeg-data"
GIF = b"GIF89a" + b"gif-data"
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"webp-data"


# ── fakes ─────────────────────────────────────────────────────────────────────


class FakeEmailClient:
    """Stands in for azure.communication.email.aio.EmailClient."""

    sent_messages = []
    send_kwargs = []
    result = {"id": "msg-123", "status": "Succeeded"}
    error = None
    result_error = None
    send_delay = 0
    result_delay = 0

    @classmethod
    def from_connection_string(cls, connection_string):
        return cls()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def begin_send(self, message, **kwargs):
        if FakeEmailClient.send_delay:
            await asyncio.sleep(FakeEmailClient.send_delay)
        if FakeEmailClient.error:
            raise FakeEmailClient.error
        FakeEmailClient.sent_messages.append(message)
        FakeEmailClient.send_kwargs.append(kwargs)
        return SimpleNamespace(result=self._result)

    async def _result(self):
        if FakeEmailClient.result_delay:
            await asyncio.sleep(FakeEmailClient.result_delay)
        if FakeEmailClient.result_error:
            raise FakeEmailClient.result_error
        return FakeEmailClient.result


class FakeRateLimiter:
    def __init__(self):
        self.limit = 5
        self.reservations = {}

    async def reserve(self, key):
        reservations = self.reservations.setdefault(key, set())
        if len(reservations) >= self.limit:
            return 3600, None
        token = uuid.uuid4().hex
        reservations.add(token)
        return None, token

    async def start_send(self, key, token):
        return token in self.reservations.get(key, set())

    async def release(self, key, token):
        self.reservations.get(key, set()).discard(token)


# ── fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture()
def fake_email_client(monkeypatch):
    FakeEmailClient.sent_messages = []
    FakeEmailClient.send_kwargs = []
    FakeEmailClient.result = {"id": "msg-123", "status": "Succeeded"}
    FakeEmailClient.error = None
    FakeEmailClient.result_error = None
    FakeEmailClient.send_delay = 0
    FakeEmailClient.result_delay = 0

    monkeypatch.setattr(email_router, "EmailClient", FakeEmailClient)
    monkeypatch.setattr(email_router, "AZURE_EMAIL_CONNECTION_STRING", "endpoint=fake")
    monkeypatch.setattr(email_router, "EMAIL_SENDER_ADDRESS", SENDER)
    monkeypatch.setattr(email_router, "EMAIL_SUPPORT_RECIPIENTS", [SUPPORT_INBOX])

    # A fresh limiter per test, so earlier tests do not use up the budget.
    monkeypatch.setattr(
        email_router,
        "email_rate_limiter",
        FakeRateLimiter(),
    )
    return FakeEmailClient


def make_client(role="user", email=SUBMITTER, user_id="user-1"):
    app = FastAPI()
    app.include_router(email_router.router, prefix="/api/v1/email", tags=["email"])
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=user_id, role=role, email=email
    )
    return TestClient(app)


@pytest.fixture()
def client(fake_email_client):
    return make_client()


ISSUE_FORM = {
    "email": SUBMITTER,
    "description": "Chat freezes after uploading a PDF",
    "stepsToReproduce": "1. Open a chat\n2. Upload a PDF",
}
SUGGESTION_FORM = {
    "email": SUBMITTER,
    "description": "Add a dark mode toggle to the sidebar",
}

# (path, form data, expected subject, expected title) for behaviour both share
ENDPOINTS = [
    pytest.param(
        "/api/v1/email/issue",
        ISSUE_FORM,
        f"CANCHAT Issue Report - {SUBMITTER}",
        "Issue Report",
        id="issue",
    ),
    pytest.param(
        "/api/v1/email/suggestion",
        SUGGESTION_FORM,
        f"CANCHAT Suggestion - {SUBMITTER}",
        "Suggestion",
        id="suggestion",
    ),
]


def user_attachments(message):
    """Attachments other than the inline logo."""
    return [a for a in message["attachments"] if "contentId" not in a]


# ── behaviour shared by both endpoints ────────────────────────────────────────


@pytest.mark.parametrize("path, form, subject, title", ENDPOINTS)
class TestSharedBehaviour:
    def test_openapi_has_one_email_tag(self, client, path, form, subject, title):
        operation = client.get("/openapi.json").json()["paths"][path]["post"]
        assert operation["tags"] == ["email"]

    def test_sends_to_support_inbox(
        self, client, fake_email_client, path, form, subject, title
    ):
        response = client.post(path, data=form)

        assert response.status_code == 200
        assert response.json() == {
            "success": True,
            "messageId": "msg-123",
            "omittedAttachments": [],
        }

        [message] = fake_email_client.sent_messages
        assert message["senderAddress"] == SENDER
        assert message["recipients"] == {"to": [{"address": SUPPORT_INBOX}]}
        assert message["replyTo"] == [{"address": SUBMITTER}]
        assert message["content"]["subject"] == subject

    def test_sends_to_every_support_recipient(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        recipients = [SUPPORT_INBOX, "second@example.gc.ca"]
        monkeypatch.setattr(email_router, "EMAIL_SUPPORT_RECIPIENTS", recipients)
        client.post(path, data=form)

        message = fake_email_client.sent_messages[0]
        assert message["recipients"] == {
            "to": [{"address": SUPPORT_INBOX}, {"address": "second@example.gc.ca"}]
        }

    def test_no_recipients_returns_503(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        monkeypatch.setattr(email_router, "EMAIL_SUPPORT_RECIPIENTS", [])
        response = client.post(path, data=form)

        assert response.status_code == 503
        assert response.json()["detail"] == "Email service is not configured."
        assert fake_email_client.sent_messages == []

    def test_body_includes_title_and_submitter(
        self, client, fake_email_client, path, form, subject, title
    ):
        client.post(path, data=form)

        content = fake_email_client.sent_messages[0]["content"]
        assert title in content["html"]
        assert title in content["plainText"]
        assert form["description"] in content["html"]
        assert form["description"] in content["plainText"]
        assert SUBMITTER in content["plainText"]

    def test_html_document_has_accessible_structure(
        self, client, fake_email_client, path, form, subject, title
    ):
        response = client.post(path, data={**form, "description": "Écran figé"})

        assert response.status_code == 200
        html = fake_email_client.sent_messages[0]["content"]["html"]
        document = BeautifulSoup(html, "html.parser")
        assert document.html["lang"] == "en"
        assert document.head.find("meta", charset="utf-8")
        assert document.head.find("meta", attrs={"name": "viewport"})["content"] == (
            "width=device-width, initial-scale=1"
        )
        assert document.head.title.get_text() == subject
        assert document.body.h1.get_text(strip=True) == title
        assert "Écran figé" in document.body.get_text()

    def test_subject_is_escaped_in_document_title(
        self, fake_email_client, path, form, subject, title
    ):
        submitter = 'jane</title><script>alert("x")</script>@example.gc.ca'
        response = make_client(email=submitter).post(path, data=form)

        assert response.status_code == 200
        message = fake_email_client.sent_messages[0]
        document = BeautifulSoup(message["content"]["html"], "html.parser")
        assert document.head.title.get_text() == message["content"]["subject"]
        assert document.find("script") is None

    def test_submitter_is_a_mailto_link_with_reply_subject(
        self, client, fake_email_client, path, form, subject, title
    ):
        client.post(path, data=form)

        html = fake_email_client.sent_messages[0]["content"]["html"]
        reply_subject = quote("Re: " + subject, safe="/")
        assert f'href="mailto:{SUBMITTER}?subject={reply_subject}"' in html

    def test_escapes_user_input_in_html(
        self, client, fake_email_client, path, form, subject, title
    ):
        form = {**form, "description": "<script>alert(1)</script>"}
        client.post(path, data=form)

        content = fake_email_client.sent_messages[0]["content"]
        assert "<script>" not in content["html"]
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in content["html"]
        # Plain text is not HTML, so it keeps the input as typed.
        assert "<script>alert(1)</script>" in content["plainText"]

    def test_escapes_submitter_inside_link(
        self, fake_email_client, path, form, subject, title
    ):
        make_client(email='x" onmouseover="alert(1)').post(path, data=form)

        html = fake_email_client.sent_messages[0]["content"]["html"]
        assert 'onmouseover="alert(1)"' not in html

    def test_submitter_cannot_inject_mailto_params(
        self, fake_email_client, path, form, subject, title
    ):
        make_client(email="x@example.gc.ca?bcc=evil@example.com").post(path, data=form)

        html = fake_email_client.sent_messages[0]["content"]["html"]
        assert 'href="mailto:x@example.gc.ca?bcc=' not in html
        assert 'href="mailto:x@example.gc.ca%3Fbcc%3Devil@example.com?subject=' in html

    def test_ignores_client_supplied_email(
        self, client, fake_email_client, path, form, subject, title
    ):
        form = {**form, "email": "attacker@example.com"}
        response = client.post(path, data=form)

        assert response.status_code == 200
        message = fake_email_client.sent_messages[0]
        assert message["replyTo"] == [{"address": SUBMITTER}]
        assert "attacker@example.com" not in message["content"]["html"]
        assert "attacker@example.com" not in message["content"]["plainText"]

    def test_accepts_description_at_max_length(
        self, client, fake_email_client, path, form, subject, title
    ):
        form = {**form, "description": "a" * email_router.MAX_TEXT_LENGTH}
        response = client.post(path, data=form)

        assert response.status_code == 200

    def test_rejects_description_over_max_length(
        self, client, fake_email_client, path, form, subject, title
    ):
        form = {**form, "description": "a" * (email_router.MAX_TEXT_LENGTH + 1)}
        response = client.post(path, data=form)

        assert response.status_code == 422
        assert fake_email_client.sent_messages == []

    def test_body_leaves_out_environment_and_version(
        self, client, fake_email_client, path, form, subject, title
    ):
        client.post(path, data=form)

        content = fake_email_client.sent_messages[0]["content"]
        assert "Environment" not in content["plainText"]
        assert "App Version" not in content["plainText"]

    def test_embeds_logo_as_inline_attachment(
        self, client, fake_email_client, path, form, subject, title
    ):
        client.post(path, data=form)

        message = fake_email_client.sent_messages[0]
        logo = message["attachments"][0]
        assert logo["contentId"] == email_router.LOGO_CID
        assert logo["contentType"] == "image/png"
        assert f'src="cid:{email_router.LOGO_CID}"' in message["content"]["html"]
        assert user_attachments(message) == []

    def test_sends_without_logo_when_file_is_missing(
        self,
        client,
        fake_email_client,
        monkeypatch,
        tmp_path,
        path,
        form,
        subject,
        title,
    ):
        monkeypatch.setattr(email_router, "LOGO_PATH", tmp_path / "missing.png")
        email_router.get_logo_attachment.cache_clear()
        try:
            response = client.post(path, data=form)
        finally:
            email_router.get_logo_attachment.cache_clear()

        assert response.status_code == 200
        message = fake_email_client.sent_messages[0]
        assert message["attachments"] == []
        assert "cid:" not in message["content"]["html"]
        assert "CANChat" in message["content"]["html"]

    def test_attaches_uploaded_files(
        self, client, fake_email_client, path, form, subject, title
    ):
        files = [
            ("files", ("screenshot.png", PNG, "image/png")),
            ("files", ("photo.jpg", JPEG, "image/jpeg")),
        ]
        client.post(path, data=form, files=files)

        attachments = user_attachments(fake_email_client.sent_messages[0])
        assert attachments == [
            {
                "name": "screenshot.png",
                "contentType": "image/png",
                "contentInBase64": base64.b64encode(PNG).decode(),
            },
            {
                "name": "photo.jpg",
                "contentType": "image/jpeg",
                "contentInBase64": base64.b64encode(JPEG).decode(),
            },
        ]

    def test_skips_empty_files(
        self, client, fake_email_client, path, form, subject, title
    ):
        files = [
            ("files", ("empty.png", b"", "image/png")),
            ("files", ("screenshot.png", PNG, "image/png")),
        ]
        client.post(path, data=form, files=files)

        attachments = user_attachments(fake_email_client.sent_messages[0])
        assert [a["name"] for a in attachments] == ["screenshot.png"]

    @pytest.mark.parametrize(
        "content, expected_type",
        [
            (PNG, "image/png"),
            (JPEG, "image/jpeg"),
            (GIF, "image/gif"),
            (WEBP, "image/webp"),
        ],
    )
    def test_accepts_supported_image_types(
        self,
        client,
        fake_email_client,
        path,
        form,
        subject,
        title,
        content,
        expected_type,
    ):
        files = [("files", ("image", content, "application/octet-stream"))]
        response = client.post(path, data=form, files=files)

        assert response.status_code == 200
        [attachment] = user_attachments(fake_email_client.sent_messages[0])
        assert attachment["contentType"] == expected_type

    @pytest.mark.parametrize(
        "filename, content, claimed_type",
        [
            ("notes.txt", b"plain text", "text/plain"),
            ("disguised.png", b"MZ\x90\x00 executable", "image/png"),
            ("icon.svg", b'<svg onload="alert(1)"></svg>', "image/svg+xml"),
            ("page.html", b"<html><script></script></html>", "image/png"),
        ],
    )
    def test_rejects_files_that_are_not_supported_images(
        self,
        client,
        fake_email_client,
        path,
        form,
        subject,
        title,
        filename,
        content,
        claimed_type,
    ):
        files = [("files", (filename, content, claimed_type))]
        response = client.post(path, data=form, files=files)

        assert response.status_code == 400
        assert response.json()["detail"] == (
            "Only PNG, JPEG, GIF and WebP images can be attached."
        )
        assert fake_email_client.sent_messages == []

    def test_uses_detected_type_not_client_content_type(
        self, client, fake_email_client, path, form, subject, title
    ):
        files = [("files", ("screenshot.png", PNG, "text/html"))]
        client.post(path, data=form, files=files)

        [attachment] = user_attachments(fake_email_client.sent_messages[0])
        assert attachment["contentType"] == "image/png"

    def test_rejects_more_than_max_files(
        self, client, fake_email_client, path, form, subject, title
    ):
        files = [
            ("files", (f"shot-{i}.png", PNG, "image/png"))
            for i in range(email_router.MAX_FILES + 1)
        ]
        response = client.post(path, data=form, files=files)

        assert response.status_code == 400
        assert response.json()["detail"] == (
            f"You can only upload up to {email_router.MAX_FILES} files."
        )
        assert fake_email_client.sent_messages == []

    def test_strips_paths_from_filenames(
        self, client, fake_email_client, path, form, subject, title
    ):
        files = [
            ("files", ("../../etc/shot.png", PNG, "image/png")),
            ("files", ("C:\\Users\\jane\\photo.jpg", JPEG, "image/jpeg")),
        ]
        client.post(path, data=form, files=files)

        attachments = user_attachments(fake_email_client.sent_messages[0])
        assert [a["name"] for a in attachments] == ["shot.png", "photo.jpg"]

    def test_omits_attachments_over_size_limit(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        monkeypatch.setattr(email_router, "MAX_ATTACHMENT_BYTES", len(PNG) + 5)
        files = [
            ("files", ("small.png", PNG, "image/png")),
            ("files", ("huge.png", PNG + b"x" * 50, "image/png")),
        ]
        response = client.post(path, data=form, files=files)

        assert response.status_code == 200
        assert response.json()["omittedAttachments"] == ["huge.png"]
        message = fake_email_client.sent_messages[0]
        assert [a["name"] for a in user_attachments(message)] == ["small.png"]
        assert "huge.png" in message["content"]["plainText"]
        assert "Attachments omitted" in message["content"]["plainText"]

    def test_omits_attachment_when_complete_message_exceeds_limit(
        self, client, fake_email_client, path, form, subject, title
    ):
        form = {
            **form,
            "description": "😀" * email_router.MAX_TEXT_LENGTH,
            **(
                {"stepsToReproduce": "😀" * email_router.MAX_TEXT_LENGTH}
                if "stepsToReproduce" in form
                else {}
            ),
        }
        image = PNG + b"x" * (email_router.MAX_ATTACHMENT_BYTES - len(PNG))
        response = client.post(
            path, data=form, files=[("files", ("large.png", image, "image/png"))]
        )

        assert response.status_code == 200
        assert response.json()["omittedAttachments"] == ["large.png"]
        [message] = fake_email_client.sent_messages
        assert len(json.dumps(message).encode("utf-8")) <= 10_000_000
        assert user_attachments(message) == []
        assert "large.png" in message["content"]["plainText"]

    def test_rejects_message_that_exceeds_limit_without_user_attachments(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        monkeypatch.setattr(email_router, "MAX_EMAIL_MESSAGE_BYTES", 1)

        response = client.post(path, data=form)

        assert response.status_code == 413
        assert fake_email_client.sent_messages == []

    def test_serialized_size_boundary(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        assert client.post(path, data=form).status_code == 200
        message = fake_email_client.sent_messages[-1]
        size = len(HttpRequest("POST", "https://localhost", json=message).body.encode())

        monkeypatch.setattr(email_router, "MAX_EMAIL_MESSAGE_BYTES", size)
        assert client.post(path, data=form).status_code == 200
        monkeypatch.setattr(email_router, "MAX_EMAIL_MESSAGE_BYTES", size - 1)
        assert client.post(path, data=form).status_code == 413
        assert len(fake_email_client.sent_messages) == 2

    def test_rejects_if_omission_notice_still_exceeds_limit(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        assert client.post(path, data=form).status_code == 200
        message = fake_email_client.sent_messages.pop()
        limit = len(
            HttpRequest("POST", "https://localhost", json=message).body.encode()
        )
        monkeypatch.setattr(email_router, "MAX_EMAIL_MESSAGE_BYTES", limit)

        response = client.post(
            path, data=form, files=[("files", ("image.png", PNG, "image/png"))]
        )

        assert response.status_code == 413
        assert fake_email_client.sent_messages == []

    def test_rechecks_after_each_omission(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        assert client.post(path, data=form).status_code == 200
        base_message = fake_email_client.sent_messages.pop()
        sections = (
            [
                ("Description", form["description"]),
                ("Steps to Reproduce", form["stepsToReproduce"]),
            ]
            if "stepsToReproduce" in form
            else [("Suggestion", form["description"])]
        )
        plain, html = email_router.build_email_body(
            title,
            subject,
            SUBMITTER,
            [
                *sections,
                *email_router.omitted_section(["third.png", "second.png", "first.png"]),
            ],
        )
        base_message["content"]["plainText"] = plain
        base_message["content"]["html"] = html
        limit = len(
            HttpRequest("POST", "https://localhost", json=base_message).body.encode()
        )
        monkeypatch.setattr(email_router, "MAX_EMAIL_MESSAGE_BYTES", limit)
        monkeypatch.setattr(email_router, "MAX_ATTACHMENT_BYTES", 2 * (len(PNG) + 2048))

        response = client.post(
            path,
            data=form,
            files=[
                ("files", ("first.png", PNG + b"x" * 2048, "image/png")),
                ("files", ("second.png", PNG + b"x" * 2048, "image/png")),
                ("files", ("third.png", PNG, "image/png")),
            ],
        )

        assert response.status_code == 200
        assert response.json()["omittedAttachments"] == [
            "third.png",
            "second.png",
            "first.png",
        ]
        [message] = fake_email_client.sent_messages
        assert user_attachments(message) == []
        assert "first.png" in message["content"]["plainText"]
        assert "second.png" in message["content"]["plainText"]
        assert "third.png" in message["content"]["plainText"]
        assert (
            len(HttpRequest("POST", "https://localhost", json=message).body.encode())
            <= limit
        )

    def test_polls_with_short_interval(
        self, client, fake_email_client, path, form, subject, title
    ):
        client.post(path, data=form)

        assert fake_email_client.send_kwargs[0]["polling_interval"] == (
            email_router.EMAIL_POLLING_INTERVAL_SECONDS
        )

    def test_send_timeout_returns_504(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        monkeypatch.setattr(email_router, "EMAIL_SEND_TIMEOUT_SECONDS", 0.01)
        fake_email_client.result_delay = 1
        response = client.post(path, data=form)

        assert response.status_code == 504
        assert response.json()["detail"] == "Timed out sending email."

    def test_initial_send_timeout_returns_504(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        monkeypatch.setattr(email_router, "EMAIL_SEND_TIMEOUT_SECONDS", 0.02)
        fake_email_client.send_delay = 0.1
        response = client.post(path, data=form)

        assert response.status_code == 504
        assert response.json()["detail"] == "Timed out sending email."
        assert fake_email_client.sent_messages == []

    def test_send_and_poll_share_timeout(
        self, client, fake_email_client, monkeypatch, path, form, subject, title
    ):
        monkeypatch.setattr(email_router, "EMAIL_SEND_TIMEOUT_SECONDS", 0.1)
        fake_email_client.send_delay = 0.07
        fake_email_client.result_delay = 0.07
        response = client.post(path, data=form)

        assert len(fake_email_client.sent_messages) == 1
        assert response.status_code == 504
        assert response.json()["detail"] == "Timed out sending email."

    def test_poller_error_returns_502(
        self, client, fake_email_client, path, form, subject, title
    ):
        fake_email_client.result_error = HttpResponseError("Operation failed")
        response = client.post(path, data=form)

        assert response.status_code == 502
        assert response.json()["detail"] == "Failed to send email."

    def test_unverified_user_is_rejected(
        self, fake_email_client, path, form, subject, title
    ):
        response = make_client(role="pending").post(path, data=form)

        assert response.status_code == 401
        assert fake_email_client.sent_messages == []

    @pytest.mark.parametrize(
        "setting", ["AZURE_EMAIL_CONNECTION_STRING", "EMAIL_SENDER_ADDRESS"]
    )
    def test_not_configured_returns_503(
        self,
        client,
        fake_email_client,
        monkeypatch,
        path,
        form,
        subject,
        title,
        setting,
    ):
        monkeypatch.setattr(email_router, setting, "")
        response = client.post(path, data=form)

        assert response.status_code == 503
        assert response.json()["detail"] == "Email service is not configured."
        assert fake_email_client.sent_messages == []

    def test_failed_send_returns_502(
        self, client, fake_email_client, path, form, subject, title
    ):
        fake_email_client.result = {
            "id": "msg-123",
            "status": "Failed",
            "error": {"message": "Recipient rejected"},
        }
        response = client.post(path, data=form)

        assert response.status_code == 502
        assert response.json()["detail"] == "Failed to send email."

    def test_client_error_returns_generic_500(
        self, client, fake_email_client, caplog, path, form, subject, title
    ):
        fake_email_client.error = RuntimeError("secret connection details")
        response = client.post(path, data=form)

        assert response.status_code == 500
        detail = response.json()["detail"]
        assert detail == "An unexpected error occurred while processing your request."
        assert "secret" not in detail
        [record] = [
            record
            for record in caplog.records
            if record.getMessage() == f"Unexpected error while sending {title.lower()}"
        ]
        assert record.exc_info is not None


# ── endpoint-specific fields ──────────────────────────────────────────────────


class TestRateLimit:
    def test_two_clients_share_redis_budget(self, fake_email_client, monkeypatch):
        redis_url = os.environ.get("TEST_REDIS_URL")
        if not redis_url:
            pytest.skip("Set TEST_REDIS_URL to an isolated Redis instance")
        limiter = RedisRateLimiter(redis_url, f"test-{uuid.uuid4().hex}", 2, 3600, 60)
        monkeypatch.setattr(email_router, "email_rate_limiter", limiter)
        first = make_client()
        second = make_client()
        try:
            assert first.post("/api/v1/email/issue", data=ISSUE_FORM).status_code == 200
            response = second.post(
                "/api/v1/email/suggestion",
                data=SUGGESTION_FORM,
                files=[("files", ("bad.txt", b"not an image", "text/plain"))],
            )
            assert response.status_code == 400
            assert (
                second.post(
                    "/api/v1/email/suggestion", data=SUGGESTION_FORM
                ).status_code
                == 200
            )
            assert first.post("/api/v1/email/issue", data=ISSUE_FORM).status_code == 429
        finally:

            async def cleanup():
                async with Redis.from_url(redis_url) as redis:
                    await redis.delete(limiter._key("user-1"))

            asyncio.run(cleanup())

    def test_cancelled_request_releases_reservation(
        self, fake_email_client, monkeypatch
    ):
        monkeypatch.setattr(email_router.email_rate_limiter, "limit", 1)

        async def cancel_request():
            user = SimpleNamespace(id="user-1")
            dependency = email_router.rate_limited_user(user)
            assert (await anext(dependency)).user is user
            with pytest.raises(asyncio.CancelledError):
                await dependency.athrow(asyncio.CancelledError())

        asyncio.run(cancel_request())
        assert asyncio.run(email_router.email_rate_limiter.reserve("user-1"))[0] is None

    def test_cancelled_send_keeps_reservation(self, fake_email_client, monkeypatch):
        monkeypatch.setattr(email_router.email_rate_limiter, "limit", 1)

        async def cancel_request():
            dependency = email_router.rate_limited_user(SimpleNamespace(id="user-1"))
            reservation = await anext(dependency)
            await reservation.start_send()
            with pytest.raises(asyncio.CancelledError):
                await dependency.athrow(asyncio.CancelledError())

        asyncio.run(cancel_request())
        assert asyncio.run(email_router.email_rate_limiter.reserve("user-1"))[0] == 3600

    @pytest.mark.parametrize("path, form, subject, title", ENDPOINTS)
    @pytest.mark.parametrize(
        "failure, expected_status",
        [
            ("invalid_image", 400),
            ("invalid_text", 422),
            ("not_configured", 503),
            ("confirmed_failed", 502),
        ],
    )
    def test_failed_submissions_do_not_consume_budget(
        self,
        client,
        fake_email_client,
        monkeypatch,
        path,
        form,
        subject,
        title,
        failure,
        expected_status,
    ):
        for _ in range(3):
            assert client.post(path, data=form).status_code == 200

        data = form
        files = None
        with monkeypatch.context() as patch:
            if failure == "invalid_image":
                files = [("files", ("bad.txt", b"not an image", "text/plain"))]
            elif failure == "invalid_text":
                data = {**form, "description": "x" * (email_router.MAX_TEXT_LENGTH + 1)}
            elif failure == "not_configured":
                patch.setattr(email_router, "AZURE_EMAIL_CONNECTION_STRING", "")
            elif failure == "confirmed_failed":
                patch.setattr(fake_email_client, "result", {"status": "Failed"})

            for _ in range(3):
                assert (
                    client.post(path, data=data, files=files).status_code
                    == expected_status
                )

        for _ in range(2):
            assert client.post(path, data=form).status_code == 200
        assert client.post(path, data=form).status_code == 429

    @pytest.mark.parametrize("path, form, subject, title", ENDPOINTS)
    @pytest.mark.parametrize(
        "failure, expected_status",
        [("send_failed", 502), ("send_timeout", 504), ("unexpected_error", 500)],
    )
    def test_unknown_send_outcomes_keep_reservation(
        self,
        client,
        fake_email_client,
        monkeypatch,
        path,
        form,
        subject,
        title,
        failure,
        expected_status,
    ):
        if failure == "send_failed":
            monkeypatch.setattr(fake_email_client, "error", HttpResponseError("failed"))
        elif failure == "send_timeout":
            monkeypatch.setattr(email_router, "EMAIL_SEND_TIMEOUT_SECONDS", 0.001)
            monkeypatch.setattr(fake_email_client, "send_delay", 0.01)
        else:
            monkeypatch.setattr(fake_email_client, "error", RuntimeError("failed"))

        for _ in range(5):
            assert client.post(path, data=form).status_code == expected_status
        assert client.post(path, data=form).status_code == 429

    @pytest.mark.parametrize("path, form, subject, title", ENDPOINTS)
    @pytest.mark.parametrize("method", ["reserve", "start_send"])
    def test_redis_failure_prevents_send(
        self, client, fake_email_client, monkeypatch, path, form, subject, title, method
    ):
        async def fail(*args):
            raise RedisConnectionError("unavailable")

        monkeypatch.setattr(email_router.email_rate_limiter, method, fail)
        response = client.post(path, data=form)
        assert response.status_code == 503
        assert fake_email_client.sent_messages == []

    def test_sixth_submission_in_window_returns_429(self, client, fake_email_client):
        for _ in range(5):
            assert (
                client.post("/api/v1/email/issue", data=ISSUE_FORM).status_code == 200
            )

        response = client.post("/api/v1/email/issue", data=ISSUE_FORM)

        assert response.status_code == 429
        assert response.json()["detail"] == (
            "You've sent too many reports. Please try again later."
        )
        assert 0 < int(response.headers["Retry-After"]) <= 3600
        assert len(fake_email_client.sent_messages) == 5

    def test_issues_and_suggestions_share_one_budget(self, client, fake_email_client):
        for _ in range(3):
            client.post("/api/v1/email/issue", data=ISSUE_FORM)
        for _ in range(2):
            client.post("/api/v1/email/suggestion", data=SUGGESTION_FORM)

        response = client.post("/api/v1/email/suggestion", data=SUGGESTION_FORM)

        assert response.status_code == 429

    def test_each_user_has_their_own_budget(self, fake_email_client):
        first_user = make_client(user_id="user-1")
        for _ in range(5):
            first_user.post("/api/v1/email/issue", data=ISSUE_FORM)
        assert (
            first_user.post("/api/v1/email/issue", data=ISSUE_FORM).status_code == 429
        )

        second_user = make_client(user_id="user-2", email="john@example.gc.ca")
        response = second_user.post("/api/v1/email/issue", data=ISSUE_FORM)

        assert response.status_code == 200


class TestIssueFields:
    def test_includes_steps_to_reproduce(self, client, fake_email_client):
        client.post("/api/v1/email/issue", data=ISSUE_FORM)

        content = fake_email_client.sent_messages[0]["content"]
        assert "Steps to Reproduce" in content["html"]
        assert "1. Open a chat\n2. Upload a PDF" in content["plainText"]

    def test_missing_steps_returns_422(self, client, fake_email_client):
        form = {k: v for k, v in ISSUE_FORM.items() if k != "stepsToReproduce"}
        response = client.post("/api/v1/email/issue", data=form)

        assert response.status_code == 422
        assert fake_email_client.sent_messages == []

    def test_rejects_steps_over_max_length(self, client, fake_email_client):
        form = {
            **ISSUE_FORM,
            "stepsToReproduce": "a" * (email_router.MAX_TEXT_LENGTH + 1),
        }
        response = client.post("/api/v1/email/issue", data=form)

        assert response.status_code == 422
        assert fake_email_client.sent_messages == []


class TestSuggestionFields:
    def test_labels_description_as_suggestion(self, client, fake_email_client):
        client.post("/api/v1/email/suggestion", data=SUGGESTION_FORM)

        content = fake_email_client.sent_messages[0]["content"]
        assert (
            "Suggestion:\nAdd a dark mode toggle to the sidebar" in content["plainText"]
        )
        assert "Steps to Reproduce" not in content["plainText"]


def test_size_measurement_matches_sdk_request(client, fake_email_client):
    response = client.post(
        "/api/v1/email/issue",
        data={**ISSUE_FORM, "description": 'Unicode 😀, quotes " and <markup>'},
        files=[("files", ("image.png", PNG, "image/png"))],
    )
    assert response.status_code == 200
    [message] = fake_email_client.sent_messages
    expected_body = HttpRequest("POST", "https://localhost", json=message).body
    captured = []

    class CaptureTransport(AsyncHttpTransport):
        async def open(self):
            pass

        async def close(self):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            await self.close()

        async def send(self, request, **kwargs):
            captured.append(request.body)
            raise RuntimeError("request captured")

    async def capture_request():
        async with AzureEmailClient(
            endpoint="https://example.com",
            credential=AzureKeyCredential("YWJjZA=="),
            transport=CaptureTransport(),
        ) as sdk_client:
            with pytest.raises(RuntimeError, match="request captured"):
                await sdk_client.begin_send(message)

    asyncio.run(capture_request())
    assert captured == [expected_body]
    assert len(captured[0].encode("utf-8")) <= email_router.MAX_EMAIL_MESSAGE_BYTES


# ── helpers ───────────────────────────────────────────────────────────────────


class TestSafeFilename:
    @pytest.mark.parametrize(
        "filename, expected",
        [
            ("shot\r\n.png", "shot.png"),
            ("tab\there.png", "tabhere.png"),
            ("nul\x00byte.png", "nulbyte.png"),
            ("../../etc/passwd", "passwd"),
            ("C:\\Users\\jane\\photo.jpg", "photo.jpg"),
            ("", "attachment-2"),
            (None, "attachment-2"),
            ("\r\n", "attachment-2"),
            ("a" * 300 + ".png", "a" * 255),
        ],
    )
    def test_cleans_client_filenames(self, filename, expected):
        assert email_router.safe_filename(filename, 2) == expected
