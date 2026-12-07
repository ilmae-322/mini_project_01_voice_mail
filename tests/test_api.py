"""REST API · Jinja2 화면 (TestClient + InMemorySaver, 모델만 가짜)"""

import pytest
from fastapi.testclient import TestClient

from shared.core.config import settings


@pytest.fixture
def client(monkeypatch, fake_models, contacts_file):
    monkeypatch.setattr(settings, "checkpointer_backend", "memory")  # DB 없이 실행
    from main import app

    with TestClient(app) as c:  # with 블록 안에서 lifespan(그래프 컴파일) 실행
        yield c


# ── REST API ──────────────────────────────────────────────────
def test_health(client):
    body = client.get("/v1/system/health").json()
    assert body["success"] is True
    assert body["data"]["checkpointer"] == "memory"


def test_process_and_history(client, audio_file):
    res = client.post("/v1/voice-mail/process", json={"audio_path": str(audio_file), "thread_id": "api-1"})
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["recipient_email"] == "seungjin.chung@company.com"
    assert data["status"] == "발송 완료"

    history = client.get("/v1/voice-mail/api-1/history").json()["data"]
    assert history["final_state"]["contacts"]["정승진"] == "seungjin.chung@company.com"
    assert history["steps"][-1]["next"] == []


def test_validation_error_returns_field_map(client):
    res = client.post("/v1/voice-mail/process", json={"audio_path": ""})
    assert res.status_code == 422
    errors = res.json()["errors"]
    assert "audio_path" in errors and "thread_id" in errors


def test_thread_id_with_slash_is_rejected(client, audio_file):
    res = client.post("/v1/voice-mail/process", json={"audio_path": str(audio_file), "thread_id": "a/b"})
    assert res.status_code == 422


@pytest.mark.parametrize(
    ("method", "url", "payload", "code"),
    [
        ("post", "/v1/voice-mail/process", {"audio_path": "data/audio/nope.wav", "thread_id": "x"}, "AUDIO_NOT_FOUND"),
        ("get", "/v1/voice-mail/nothing/history", None, "THREAD_NOT_FOUND"),
    ],
)
def test_not_found(client, method, url, payload, code):
    res = getattr(client, method)(url, json=payload) if payload else getattr(client, method)(url)
    assert res.status_code == 404
    assert res.json()["code"] == code


def test_model_failure_returns_502(client, fake_models, audio_file):
    fake_models.fail = True
    res = client.post("/v1/voice-mail/process", json={"audio_path": str(audio_file), "thread_id": "fail-1"})
    assert res.status_code == 502
    assert res.json()["code"] == "EXTERNAL_SERVICE_ERROR"


# ── Jinja2 화면 ───────────────────────────────────────────────
def test_index_page(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "음성 메일 처리" in res.text


def test_ui_process_redirects_to_result(client, fake_models, audio_file):
    fake_models.scores = [2, 5]
    res = client.post("/ui/process", data={"audio_path": str(audio_file), "thread_id": "ui-1"}, follow_redirects=False)
    assert res.status_code == 303
    assert res.headers["location"] == "/ui/threads/ui-1"

    page = client.get("/ui/threads/ui-1").text
    assert "발송 완료" in page
    assert "seungjin.chung@company.com" in page
    assert "초안 보완" in page              # 실행 경로에 보완 노드 표시
    assert "ui-1" in client.get("/").text  # 최근 실행 목록에 노출


def test_ui_errors_render_alert(client):
    res = client.post("/ui/process", data={"audio_path": "data/audio/nope.wav", "thread_id": "x"})
    assert res.status_code == 404
    assert 'class="alert"' in res.text

    res = client.get("/ui/threads/nothing")
    assert res.status_code == 404
    assert 'class="alert"' in res.text


def test_ui_audio_blocks_path_traversal(client):
    assert client.get("/ui/audio/..%2Fcontacts.json").status_code == 404
    assert client.get("/ui/audio/sample_known.wav").status_code == 200
