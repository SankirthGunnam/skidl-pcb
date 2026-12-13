"""Cursor Cloud Agents API client for editor chat."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Iterator

API_BASE = "https://api.cursor.com"
KEY_ENV = "SKIDL_CURSOR_API_KEY"
REPO_ENV = "SKIDL_CURSOR_REPO"
REF_ENV = "SKIDL_CURSOR_REF"
DEFAULT_REPO = "https://github.com/SankirthGunnam/skidl-pcb"
DEFAULT_REF = "main"
_models: tuple[float, list[dict]] | None = None


def api_key() -> str:
    return os.environ.get(KEY_ENV, "").strip()


def repo_url() -> str:
    return os.environ.get(REPO_ENV, "").strip() or DEFAULT_REPO


def repo_ref() -> str:
    return os.environ.get(REF_ENV, "").strip() or DEFAULT_REF


def _headers() -> dict[str, str]:
    key = api_key()
    if not key:
        raise RuntimeError("Add a Cursor API key to use chat.")
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _error_text(exc: urllib.error.HTTPError) -> str:
    try:
        payload = json.loads(exc.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        payload = None
    if isinstance(payload, dict):
        message = payload.get("message") or payload.get("error") or payload.get("detail")
        if isinstance(message, str) and message.strip():
            return message.strip()
    if exc.code in {401, 403}:
        return "The Cursor API key was rejected."
    return f"Cursor API request failed ({exc.code})."


def request_json(method: str, path: str, body: dict | None = None, timeout: int = 60) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        API_BASE + path,
        data=data,
        headers=_headers(),
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_error_text(exc)) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Cursor API could not be reached.") from exc
    if not raw:
        return {}
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise RuntimeError("Cursor API returned an unexpected reply.")
    return payload


def list_models() -> list[dict]:
    global _models
    now = time.monotonic()
    if _models and now - _models[0] < 600:
        return _models[1]
    payload = request_json("GET", "/v1/models")
    items = []
    for item in payload.get("items") or []:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or "").strip()
        if not model_id:
            continue
        items.append({
            "id": model_id,
            "name": str(item.get("displayName") or model_id),
        })
    _models = (now, items)
    return items


def create_agent(prompt: str, model: str = "") -> tuple[str, str]:
    body: dict = {
        "prompt": {"text": prompt},
        "repos": [{"url": repo_url(), "startingRef": repo_ref()}],
        "autoCreatePR": False,
    }
    if model:
        body["model"] = {"id": model}
    payload = request_json("POST", "/v1/agents", body)
    agent = payload.get("agent") if isinstance(payload.get("agent"), dict) else {}
    run = payload.get("run") if isinstance(payload.get("run"), dict) else {}
    agent_id = str(agent.get("id") or "")
    run_id = str(run.get("id") or agent.get("latestRunId") or "")
    if not agent_id or not run_id:
        raise RuntimeError("Cursor API did not start a chat.")
    return agent_id, run_id


def follow_up(agent_id: str, prompt: str) -> str:
    payload = request_json("POST", f"/v1/agents/{agent_id}/runs", {"prompt": {"text": prompt}})
    run = payload.get("run") if isinstance(payload.get("run"), dict) else {}
    run_id = str(run.get("id") or payload.get("runId") or "")
    if not run_id:
        raise RuntimeError("Cursor API did not start the next reply.")
    return run_id


def get_run(agent_id: str, run_id: str) -> dict:
    return request_json("GET", f"/v1/agents/{agent_id}/runs/{run_id}")


def stream_run(agent_id: str, run_id: str) -> Iterator[tuple[str, dict]]:
    request = urllib.request.Request(
        f"{API_BASE}/v1/agents/{agent_id}/runs/{run_id}/stream",
        headers={**_headers(), "Accept": "text/event-stream"},
        method="GET",
    )
    try:
        response = urllib.request.urlopen(request, timeout=1800)
    except urllib.error.HTTPError as exc:
        if exc.code == 410:
            run = get_run(agent_id, run_id)
            yield "result", {"status": run.get("status"), "text": run.get("text") or run.get("result") or ""}
            return
        raise RuntimeError(_error_text(exc)) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Cursor API stream could not be reached.") from exc
    event = "message"
    data_lines: list[str] = []
    try:
        for raw in response:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if not line:
                if data_lines:
                    text = "\n".join(data_lines)
                    try:
                        payload = json.loads(text)
                    except json.JSONDecodeError:
                        payload = {"text": text}
                    if not isinstance(payload, dict):
                        payload = {"text": str(payload)}
                    yield event, payload
                event = "message"
                data_lines = []
                continue
            if line.startswith("event:"):
                event = line[6:].strip() or "message"
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
    finally:
        response.close()
