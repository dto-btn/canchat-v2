from contextlib import contextmanager
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from open_webui.models import chats as chat_models
from open_webui.routers.chats import router
from open_webui.utils.auth import get_verified_user


@pytest.fixture
def api(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    chat_models.Chat.__table__.create(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def get_test_db():
        with session() as db:
            yield db

    monkeypatch.setattr(chat_models, "get_db", get_test_db)
    app = FastAPI()
    app.include_router(router, prefix="/api/v1/chats")
    app.dependency_overrides[get_verified_user] = lambda: SimpleNamespace(id="owner")
    with TestClient(app) as client:
        yield client, session, app
    engine.dispose()


@pytest.fixture
def chat_data():
    return {
        "title": "Original",
        "history": {
            "currentId": "a",
            "messages": {
                "a": {"id": "a", "role": "assistant", "content": "Answer"},
                "u": {"id": "u", "role": "user", "content": "Question"},
            },
        },
        "messages": [
            {"id": "u", "role": "user", "content": "Question"},
            {"id": "a", "role": "assistant", "content": "Answer", "extra": 1},
        ],
        "other": {"value": 1},
    }


def insert_chat(session, chat_data):
    with session() as db:
        db.add(
            chat_models.Chat(
                id="chat",
                user_id="owner",
                title="Original",
                chat=deepcopy(chat_data),
                created_at=100,
                updated_at=200,
            )
        )
        db.commit()


def post(client, message_id, language):
    return client.post(
        f"/api/v1/chats/chat/messages/{message_id}/response-language",
        json={"language": language},
    )


def test_set_and_reset_language_preserves_chat_and_timestamp(api, chat_data):
    client, session, _ = api
    insert_chat(session, chat_data)
    for language in ("fr", "en", None):
        response = post(client, "a", language)
        assert response.status_code == 200
        expected = deepcopy(chat_data)
        if language is not None:
            expected["history"]["messages"]["a"]["responseLanguage"] = language
            expected["messages"][1]["responseLanguage"] = language
        assert response.json()["chat"] == expected
        assert response.json()["updated_at"] == 200
        with session() as db:
            stored = db.get(chat_models.Chat, "chat")
            assert stored.chat == expected
            assert stored.updated_at == 200
            assert stored.title == "Original"


def test_ordinary_chat_update_advances_updated_at(api, chat_data, monkeypatch):
    client, session, _ = api
    insert_chat(session, chat_data)
    monkeypatch.setattr(chat_models, "time", SimpleNamespace(time=lambda: 1234))

    response = client.post("/api/v1/chats/chat", json={"chat": {"title": "Updated"}})

    assert response.status_code == 200
    assert response.json()["updated_at"] == 1234
    with session() as db:
        stored = db.get(chat_models.Chat, "chat")
        assert stored.updated_at == 1234
        assert stored.title == "Updated"


def test_missing_list_entry_is_not_created(api, chat_data):
    client, session, _ = api
    del chat_data["messages"]
    insert_chat(session, chat_data)
    response = post(client, "a", "fr")
    assert response.status_code == 200
    assert "messages" not in response.json()["chat"]
    assert (
        response.json()["chat"]["history"]["messages"]["a"]["responseLanguage"] == "fr"
    )


def test_rejects_missing_or_non_response_targets_and_other_owners(api, chat_data):
    client, session, app = api
    insert_chat(session, chat_data)
    assert post(client, "missing", "en").status_code == 404
    assert post(client, "u", "en").status_code == 404
    assert (
        client.post(
            "/api/v1/chats/missing/messages/a/response-language",
            json={"language": "en"},
        ).status_code
        == 404
    )
    app.dependency_overrides[get_verified_user] = lambda: SimpleNamespace(id="other")
    assert post(client, "a", "en").status_code == 404
    with session() as db:
        assert db.get(chat_models.Chat, "chat").chat == chat_data


def test_database_errors_are_not_reported_as_success(api, monkeypatch):
    client, _, _ = api

    def fail(*args):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(chat_models.Chats, "update_response_language", fail)
    with pytest.raises(RuntimeError, match="database unavailable"):
        post(client, "a", "en")


def test_requires_authentication(api, chat_data):
    client, session, app = api
    insert_chat(session, chat_data)
    app.dependency_overrides.clear()
    assert post(client, "a", "en").status_code in (401, 403)


@pytest.mark.parametrize("body", [{}, {"language": "es"}, {"language": 1}])
def test_rejects_invalid_input(api, chat_data, body):
    client, session, _ = api
    insert_chat(session, chat_data)
    response = client.post("/api/v1/chats/chat/messages/a/response-language", json=body)
    assert response.status_code == 422
    with session() as db:
        assert db.get(chat_models.Chat, "chat").chat == chat_data


@pytest.mark.parametrize("conflicts, expected_status", [(1, 200), (3, 409)])
def test_retries_concurrent_changes_without_losing_them(
    api, chat_data, conflicts, expected_status
):
    client, session, _ = api
    insert_chat(session, chat_data)
    engine = session.kw["bind"]
    writes = []

    def concurrent_write(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE chat SET chat=") and len(writes) < conflicts:
            writes.append(len(writes) + 2)
            changed = deepcopy(chat_data)
            changed["other"]["value"] = writes[-1]
            cursor.execute(
                "UPDATE chat SET chat=? WHERE id=?", (json.dumps(changed), "chat")
            )
            conn.connection.commit()

    event.listen(engine, "before_cursor_execute", concurrent_write)
    try:
        response = post(client, "a", "fr")
    finally:
        event.remove(engine, "before_cursor_execute", concurrent_write)
    assert response.status_code == expected_status
    assert len(writes) == conflicts
    with session() as db:
        stored = db.get(chat_models.Chat, "chat")
        if expected_status == 200:
            assert stored.chat["other"]["value"] == 2
            assert stored.chat["history"]["messages"]["a"]["responseLanguage"] == "fr"
        else:
            assert stored.chat["other"]["value"] == 4
            assert "responseLanguage" not in stored.chat["history"]["messages"]["a"]
        assert stored.updated_at == 200
