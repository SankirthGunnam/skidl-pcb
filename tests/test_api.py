"""API checks for the FastAPI editor."""

from __future__ import annotations

from fastapi.testclient import TestClient

from pathlib import Path

from skidl_pcb.agent_chat import agent_command, agent_env
from skidl_pcb.app import app
from skidl_pcb.watch import check_boards


def test_health_and_viewer() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["ok"] is True

        page = client.get("/")
        assert page.status_code == 200
        assert "SKiDL PCB" in page.text
        assert 'id="root"' in page.text
        assert "/static/assets/" in page.text

        asset = page.text.split('src="')[1].split('"')[0]
        script = client.get(asset)
        assert script.status_code == 200
        assert "/api/stream" in script.text

        styles = [part.split('"')[0] for part in page.text.split('href="')[1:] if "/static/" in part]
        assert styles
        sheet = client.get(styles[0])
        assert sheet.status_code == 200
        assert "--accent" in sheet.text


def test_status_and_docs() -> None:
    check_boards(force=True)
    with TestClient(app) as client:
        status = client.get("/api/status")
        assert status.status_code == 200
        payload = status.json()
        assert "boards" in payload
        assert "events" in payload

        docs = client.get("/docs")
        assert docs.status_code == 200

        board = next(item for item in payload["boards"] if item["name"] == "STM32-dev-baord")
        views = board["views"]
        assert views["schematic"]
        assert views["pcb_2d"]
        assert views["pcb_3d"]
        front = next(item for item in views["pcb_2d"] if item["title"] == "PCB front")
        image = client.get(front["url"])
        assert image.status_code == 200
        assert image.content.startswith(b"<?xml") or b"<svg" in image.content[:200]


def test_project_name_validation() -> None:
    with TestClient(app) as client:
        bad = client.post("/api/projects", json={"name": "bad name"})
        assert bad.status_code == 400
        assert "letters" in bad.json()["detail"]

        missing = client.post("/api/projects", json={})
        assert missing.status_code == 400


def test_project_create_when_boards_are_read_only(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("skidl_pcb.projects._writable", lambda path: False)
    monkeypatch.setattr("skidl_pcb.watch.STATE_BASE", tmp_path)
    name = "hosted-board"
    with TestClient(app) as client:
        created = client.post("/api/projects", json={"name": name})
        assert created.status_code == 200
        assert created.json()["name"] == name
        assert (tmp_path / "projects" / name / "board.py").is_file()
        assert not (Path("boards") / name).exists()

        status = client.get("/api/status")
        assert status.status_code == 200
        assert any(board["name"] == name for board in status.json()["boards"])


def test_feedback_and_chat_validation() -> None:
    with TestClient(app) as client:
        note = client.post("/api/feedback", json={"board": "no-such-board", "text": "hello"})
        assert note.status_code == 400

        chat = client.post("/api/chat", json={"message": "", "board": "smoke"})
        assert chat.status_code == 400

        snapshot = client.get("/api/chat", params={"board": "smoke"})
        assert snapshot.status_code == 200
        assert "messages" in snapshot.json()


def test_view_path_is_rejected() -> None:
    with TestClient(app) as client:
        response = client.get("/view/smoke/../status.json")
        assert response.status_code in {400, 404}


def test_published_routes_require_a_signed_in_viewer(monkeypatch) -> None:
    monkeypatch.setenv("CURSOR_APP_ID", "app_test")
    monkeypatch.setenv("CURSOR_APP_IDENTITY_ISSUER", "https://example.invalid/identity")
    with TestClient(app) as client:
        assert client.get("/api/status").status_code == 401
        assert client.get("/api/chat", params={"board": "smoke"}).status_code == 401
        assert client.post("/api/chat", json={"message": "hello", "board": "smoke"}).status_code == 401
        assert client.post("/api/projects", json={"name": "locked"}).status_code == 401
        assert client.post("/api/feedback", json={"board": "smoke", "text": "hello"}).status_code == 401
        page = client.get("/")
        assert page.status_code == 401
        assert page.json()["detail"] == "Sign in required."
        assert client.get("/api/health").status_code == 200
        chat = client.post("/api/chat", json={"message": "hello", "board": "smoke"})
        assert chat.status_code in {401, 409}


def test_chat_uses_api_when_local_agent_is_missing(monkeypatch) -> None:
    monkeypatch.setattr("skidl_pcb.agent_chat.agent_binary", lambda: (_ for _ in ()).throw(FileNotFoundError("missing")))
    monkeypatch.delenv("SKIDL_CURSOR_API_KEY", raising=False)
    from skidl_pcb.agent_chat import chat_backend

    assert chat_backend() == ""
    with TestClient(app) as client:
        response = client.post("/api/chat", json={"message": "hello", "board": "smoke"})
        assert response.status_code == 409
        assert "API key" in response.json()["detail"]

    monkeypatch.setenv("SKIDL_CURSOR_API_KEY", "test-key")
    assert chat_backend() == "api"
    def finish_api(key, message, board, model=""):
        from skidl_pcb.agent_chat import _finish

        _finish(key, "API chat is wired.")

    monkeypatch.setattr("skidl_pcb.agent_chat._run_api", finish_api)
    monkeypatch.setattr("skidl_pcb.app.list_models", lambda: [{"id": "composer-2", "name": "Composer"}])
    with TestClient(app) as client:
        models = client.get("/api/models")
        assert models.status_code == 200
        assert models.json()["models"][0]["id"] == "composer-2"
        started = client.post("/api/chat", json={"message": "hello", "board": "smoke", "model": "composer-2"})
        assert started.status_code == 200
        assert started.json()["backend"] == "api"


def test_local_agent_stays_first_when_installed(monkeypatch) -> None:
    monkeypatch.setattr("skidl_pcb.agent_chat.agent_binary", lambda: Path("/usr/bin/cursor-agent"))
    monkeypatch.setenv("SKIDL_CURSOR_API_KEY", "test-key")
    from skidl_pcb.agent_chat import chat_backend

    assert chat_backend() == "local"


def test_agent_launch_is_restricted(monkeypatch) -> None:
    monkeypatch.setenv("CURSOR_API_KEY", "should-not-leak")
    monkeypatch.setenv("SECRET_TOKEN", "should-not-leak")
    command = agent_command(Path("/usr/bin/cursor-agent"), "design a board", "smoke")
    assert "--force" not in command
    assert "--yolo" not in command
    assert "--sandbox" in command
    assert command[command.index("--sandbox") + 1] == "enabled"
    assert "--workspace" in command
    env = agent_env()
    assert "CURSOR_API_KEY" not in env
    assert "SECRET_TOKEN" not in env
    assert "PATH" in env or "HOME" in env
