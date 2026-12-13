"""Send editor chat messages to the local Cursor agent."""

from __future__ import annotations

import json
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAT_PATH = ROOT / ".watch" / "chat.json"
AGENT_VERSIONS = Path.home() / ".local" / "share" / "cursor-agent" / "versions"
LOCK = threading.Lock()
STATE = {
    "session_id": "",
    "busy": False,
    "error": "",
    "messages": [],
}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def agent_binary() -> Path:
    if not AGENT_VERSIONS.is_dir():
        raise FileNotFoundError("Cursor agent is not installed.")
    versions = sorted(
        (path for path in AGENT_VERSIONS.iterdir() if (path / "cursor-agent").is_file()),
        key=lambda path: path.name,
    )
    if not versions:
        raise FileNotFoundError("Cursor agent is not installed.")
    return versions[-1] / "cursor-agent"


def _load() -> None:
    if not CHAT_PATH.is_file():
        return
    try:
        data = json.loads(CHAT_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(data, dict):
        return
    STATE["session_id"] = str(data.get("session_id") or "")
    STATE["messages"] = data.get("messages") if isinstance(data.get("messages"), list) else []
    STATE["error"] = str(data.get("error") or "")
    STATE["busy"] = False


def _save() -> None:
    CHAT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "session_id": STATE["session_id"],
        "busy": STATE["busy"],
        "error": STATE["error"],
        "messages": STATE["messages"],
    }
    temporary = CHAT_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n")
    temporary.replace(CHAT_PATH)


def snapshot() -> dict:
    with LOCK:
        return {
            "session_id": STATE["session_id"],
            "busy": STATE["busy"],
            "error": STATE["error"],
            "messages": list(STATE["messages"]),
        }


def _prompt(message: str, board: str) -> str:
    current = board or "none"
    return f"""You are the Cursor agent for the SKiDL PCB editor.
The workspace is /home/sanki/skidl-pcb.
The user is chatting from that editor and wants you to do the work.

Current board: {current}

Rules:
- Stay inside /home/sanki/skidl-pcb.
- A project is a board directory boards/<name>/ with board.py.
- Names may use letters, digits, underscore, or hyphen. Do not use template.
- To create a project, copy boards/template to boards/<name> if needed, write the circuit in board.py, then generate with:
  .venv/bin/python -m skidl_pcb.generate boards/<name>
- Place and route a simple board when you can finish it. The smoke board is the example of a finished layout.
- Do not modify boards/smoke unless the user asks.
- Do not explore unrelated projects.
- Reply in plain language with a short final summary. Say the project name and what you created or changed. Do not include progress notes in the reply.

User message:
{message}
"""


def _run_agent(message: str, board: str) -> None:
    try:
        binary = agent_binary()
        command = [
            str(binary),
            "--print",
            "--trust",
            "--force",
            "--output-format",
            "json",
            "--workspace",
            str(ROOT),
        ]
        session_id = STATE["session_id"]
        if session_id:
            command.extend(["--resume", session_id])
        command.append(_prompt(message, board))
        completed = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=900,
            check=False,
        )
        text = (completed.stdout or "").strip()
        reply = ""
        if text:
            try:
                payload = json.loads(text.splitlines()[-1])
            except json.JSONDecodeError:
                payload = None
            if isinstance(payload, dict):
                reply = str(payload.get("result") or "").strip()
                session = str(payload.get("session_id") or "")
                if session:
                    STATE["session_id"] = session
                if payload.get("is_error"):
                    STATE["error"] = reply or "Cursor agent returned an error."
        if not reply:
            reply = (completed.stderr or text or "Cursor agent returned no reply.").strip()
        if completed.returncode != 0 and not STATE["error"]:
            STATE["error"] = reply
        with LOCK:
            STATE["messages"].append({"role": "agent", "text": reply, "at": _now()})
            STATE["busy"] = False
            _save()
    except Exception as exc:
        with LOCK:
            STATE["error"] = str(exc)
            STATE["messages"].append({"role": "agent", "text": f"Cursor agent failed: {exc}", "at": _now()})
            STATE["busy"] = False
            _save()


def start_message(message: str, board: str = "") -> dict:
    text = message.strip()
    if not text:
        raise ValueError("Write a message first.")
    if len(text) > 4000:
        raise ValueError("Message is too long.")
    with LOCK:
        if STATE["busy"]:
            raise RuntimeError("Cursor agent is already working.")
        STATE["busy"] = True
        STATE["error"] = ""
        STATE["messages"].append({"role": "user", "text": text, "at": _now()})
        _save()
    thread = threading.Thread(target=_run_agent, args=(text, board), name="pcb-chat", daemon=True)
    thread.start()
    return snapshot()


_load()
