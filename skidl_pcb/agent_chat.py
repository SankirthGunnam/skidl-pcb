"""Send editor chat messages to the local Cursor agent."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

from skidl_pcb.watch import WATCH_DIR

ROOT = Path(__file__).resolve().parents[1]
CHAT_PATH = WATCH_DIR / "chat.json"
AGENT_VERSIONS = Path.home() / ".local" / "share" / "cursor-agent" / "versions"
LOCK = threading.Lock()
SESSIONS: dict[str, dict] = {}
BOARD_NAME = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
AGENT_TIMEOUT = 1800
MAX_MESSAGES = 200
MAX_BUSY = 2


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


SAFE_ENV_KEYS = (
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "USER",
    "LOGNAME",
    "TMPDIR",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
)


def agent_env() -> dict[str, str]:
    """Pass only the variables the local agent needs. Host secrets stay out."""
    return {key: os.environ[key] for key in SAFE_ENV_KEYS if key in os.environ}


def agent_command(binary: Path, message: str, board: str, session_id: str = "") -> list[str]:
    command = [
        str(binary),
        "--print",
        "--trust",
        "--sandbox",
        "enabled",
        "--output-format",
        "stream-json",
        "--stream-partial-output",
        "--workspace",
        str(ROOT),
    ]
    if session_id:
        command.extend(["--resume", session_id])
    command.append(_prompt(message, board))
    return command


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


def session_key(board: str) -> str:
    name = str(board or "").strip()
    if not name:
        return "_workspace"
    if name == "template" or any(char not in BOARD_NAME for char in name):
        raise ValueError("Unknown project.")
    return name


def _blank() -> dict:
    return {
        "session_id": "",
        "busy": False,
        "error": "",
        "phase": "",
        "messages": [],
    }


def _session(key: str) -> dict:
    session = SESSIONS.get(key)
    if session is None:
        session = _blank()
        SESSIONS[key] = session
    return session


def _load() -> None:
    if not CHAT_PATH.is_file():
        return
    try:
        data = json.loads(CHAT_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(data, dict):
        return
    raw = data.get("sessions")
    if isinstance(raw, dict):
        for key, value in raw.items():
            if not isinstance(value, dict):
                continue
            session = _blank()
            session["session_id"] = str(value.get("session_id") or "")
            session["error"] = str(value.get("error") or "")
            session["messages"] = value.get("messages") if isinstance(value.get("messages"), list) else []
            SESSIONS[str(key)] = session
        return
    session = _blank()
    session["session_id"] = str(data.get("session_id") or "")
    session["messages"] = data.get("messages") if isinstance(data.get("messages"), list) else []
    session["error"] = str(data.get("error") or "")
    SESSIONS[_legacy_key(data)] = session


def _legacy_key(data: dict) -> str:
    blob = str(data.get("error") or "")
    for message in data.get("messages") or []:
        if isinstance(message, dict):
            blob += "\n" + str(message.get("text") or "")
    match = re.search(r"Current board: ([A-Za-z0-9_-]+)", blob)
    if not match:
        return "_workspace"
    name = match.group(1)
    from skidl_pcb.projects import board_dir

    if name != "template" and board_dir(name) is not None:
        return name
    return "_workspace"


def _save() -> None:
    CHAT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "sessions": {
            key: {
                "session_id": session["session_id"],
                "busy": session["busy"],
                "error": session["error"],
                "phase": session["phase"],
                "messages": session["messages"],
            }
            for key, session in SESSIONS.items()
        }
    }
    temporary = CHAT_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n")
    temporary.replace(CHAT_PATH)


def snapshot(board: str = "") -> dict:
    key = session_key(board)
    with LOCK:
        session = _session(key)
        return {
            "board": "" if key == "_workspace" else key,
            "session_id": session["session_id"],
            "busy": session["busy"],
            "error": session["error"],
            "phase": session["phase"],
            "messages": list(session["messages"]),
            "backend": chat_backend(),
            "sessions": {
                name: {"busy": item["busy"], "session_id": item["session_id"]}
                for name, item in SESSIONS.items()
            },
        }


def _prompt(message: str, board: str) -> str:
    current = board or "none"
    return f"""You are the Cursor agent for the SKiDL PCB editor.
The workspace is {ROOT}.
The user is chatting from that editor and wants you to do the work.

Current board: {current}

Before any board work, read and follow AGENTS.md, .cursor/rules/skidl-pcb.mdc, and the matching skill under .cursor/skills/.
Stay inside {ROOT}.
Work on the current board unless the user asks for a different project.
Do not modify boards/smoke unless the user asks.
Do not explore unrelated projects.
Reply in plain language with a short final summary. Say the project name and what you created or changed. Do not include progress notes in the reply.

User message:
{message}
"""


def _assistant_text(event: dict) -> str:
    message = event.get("message")
    if isinstance(message, str):
        return message
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text") or ""))
                elif isinstance(item, str):
                    parts.append(item)
            return "".join(parts)
    return str(event.get("text") or "")


def _open_partial(session: dict) -> dict | None:
    messages = session["messages"]
    if messages and messages[-1].get("role") == "agent" and messages[-1].get("partial"):
        return messages[-1]
    return None


def _close_partial(session: dict) -> None:
    partial = _open_partial(session)
    if partial is not None:
        partial.pop("partial", None)


def _set_partial(session: dict, text: str) -> None:
    if not text:
        return
    current = _open_partial(session)
    if current is not None:
        current["text"] = text
        current["at"] = _now()
        return
    session["messages"].append({"role": "agent", "text": text, "at": _now(), "partial": True})


def _turn_agent_texts(session: dict) -> list[str]:
    texts: list[str] = []
    for message in reversed(session["messages"]):
        if message.get("role") == "user":
            break
        if message.get("role") == "agent":
            text = str(message.get("text") or "")
            if text:
                texts.append(text)
    texts.reverse()
    return texts


def _joined_replies(text: str, texts: list[str]) -> bool:
    if len(texts) < 2 or not text:
        return False
    compact = "".join(text.split())
    return text in {"".join(texts), "\n".join(texts), "\n\n".join(texts), " ".join(texts)} or compact == "".join("".join(texts).split())


def _merge_assistant(session: dict, text: str, delta: bool) -> str:
    if not text:
        return ""
    current = _open_partial(session)
    if delta:
        if current is None:
            _set_partial(session, text)
            return text
        previous = str(current.get("text") or "")
        if text == previous:
            merged = previous
        elif text.startswith(previous) and len(text) > len(previous):
            merged = text
        else:
            merged = previous + text
        _set_partial(session, merged)
        return merged
    if current is not None:
        current["text"] = text
        current["at"] = _now()
        current.pop("partial", None)
        return text
    messages = session["messages"]
    if messages and messages[-1].get("role") == "agent" and messages[-1].get("text") == text:
        return text
    messages.append({"role": "agent", "text": text, "at": _now()})
    return text


def _finish(key: str, reply: str, error: str = "") -> None:
    with LOCK:
        session = _session(key)
        messages = session["messages"]
        current = _open_partial(session)
        joined = _joined_replies(reply, _turn_agent_texts(session))
        if current is not None:
            previous = str(current.get("text") or "")
            if reply and not joined and (reply == previous or reply.startswith(previous) or previous.startswith(reply)):
                current["text"] = reply
                current["at"] = _now()
            current.pop("partial", None)
        elif reply and not joined and not (messages and messages[-1].get("role") == "agent" and messages[-1].get("text") == reply):
            messages.append({"role": "agent", "text": reply, "at": _now()})
        session["busy"] = False
        session["phase"] = ""
        session["error"] = error
        _save()


def _run_agent(key: str, message: str, board: str) -> None:
    process = None
    timer = None
    try:
        binary = agent_binary()
        with LOCK:
            session_id = _session(key)["session_id"]
        command = agent_command(binary, message, board, session_id)
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=agent_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        stderr_text: list[str] = []

        def _read_stderr() -> None:
            if process.stderr is not None:
                stderr_text.append(process.stderr.read())

        stderr_thread = threading.Thread(target=_read_stderr, name=f"pcb-chat-err-{key}", daemon=True)
        stderr_thread.start()

        def _stop() -> None:
            if process and process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except OSError:
                    process.kill()

        timer = threading.Timer(AGENT_TIMEOUT, _stop)
        timer.daemon = True
        timer.start()
        reply = ""
        error = ""
        assert process.stdout is not None
        for line in process.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            session_id = str(event.get("session_id") or "")
            kind = str(event.get("type") or "")
            with LOCK:
                session = _session(key)
                if session_id:
                    session["session_id"] = session_id
                if kind == "thinking":
                    session["phase"] = "thinking"
                    _close_partial(session)
                elif kind == "assistant":
                    text = _assistant_text(event)
                    if text:
                        session["phase"] = "replying"
                        reply = _merge_assistant(session, text, "timestamp_ms" in event)
                elif kind in {"tool_call", "tool_result", "tool"} or kind.startswith("tool"):
                    _close_partial(session)
                elif kind == "result":
                    final = str(event.get("result") or reply).strip()
                    if final:
                        reply = final
                        current = _open_partial(session)
                        last = session["messages"][-1] if session["messages"] else None
                        previous = str(current.get("text") or "") if current is not None else ""
                        if _joined_replies(final, _turn_agent_texts(session)):
                            _close_partial(session)
                        elif current is not None and (final == previous or final.startswith(previous) or previous.startswith(final)):
                            current["text"] = final
                            current["at"] = _now()
                            current.pop("partial", None)
                        elif not (last and last.get("role") == "agent" and last.get("text") == final):
                            _close_partial(session)
                            session["messages"].append({"role": "agent", "text": final, "at": _now()})
                        else:
                            _close_partial(session)
                    else:
                        _close_partial(session)
                    if event.get("is_error"):
                        error = reply or "Cursor agent returned an error."
                _save()
        stderr_thread.join(timeout=2)
        stderr = "".join(stderr_text).strip()
        code = process.wait()
        if timer is not None:
            timer.cancel()
        if code and code < 0 and not reply:
            error = "Cursor agent stopped before it replied."
        elif code and not error:
            error = (stderr.splitlines()[-1] if stderr else "") or "Cursor agent returned an error."
        if not reply:
            reply = error or "Cursor agent returned no reply."
        _finish(key, reply, error)
    except Exception as exc:
        if process and process.poll() is None:
            process.kill()
        if timer is not None:
            timer.cancel()
        _finish(key, f"Cursor agent failed: {exc}", str(exc))


def chat_backend() -> str:
    from skidl_pcb.access import published
    from skidl_pcb.cursor_api import api_key

    if not published():
        try:
            agent_binary()
            return "local"
        except (FileNotFoundError, OSError):
            pass
    if api_key():
        return "api"
    return ""


def _cloud_prompt(message: str, board: str) -> str:
    return _prompt(message, board).replace(str(ROOT), "the checked-out repository")


def _run_api(key: str, message: str, board: str, model: str = "") -> None:
    from skidl_pcb.cursor_api import create_agent, follow_up, get_run, stream_run

    try:
        with LOCK:
            session = _session(key)
            agent_id = str(session.get("session_id") or "")
        prompt = _cloud_prompt(message, board)
        if agent_id:
            run_id = follow_up(agent_id, prompt)
        else:
            agent_id, run_id = create_agent(prompt, model)
        with LOCK:
            session = _session(key)
            session["session_id"] = agent_id
            session["phase"] = "thinking"
            _save()
        reply = ""
        error = ""
        try:
            events = stream_run(agent_id, run_id)
            for kind, event in events:
                with LOCK:
                    session = _session(key)
                    if kind == "thinking":
                        session["phase"] = "thinking"
                    elif kind == "assistant":
                        text = str(event.get("text") or "")
                        if text:
                            session["phase"] = "replying"
                            reply = _merge_assistant(session, text, True)
                    elif kind == "result":
                        final = str(event.get("text") or reply).strip()
                        status = str(event.get("status") or "")
                        if final:
                            reply = final
                            _merge_assistant(session, final, False)
                        if status and status not in {"FINISHED", "finished"}:
                            error = final or "Cursor API run did not finish."
                    elif kind == "error":
                        error = str(event.get("message") or "Cursor API stream failed.")
                    _save()
        except RuntimeError:
            run = get_run(agent_id, run_id)
            reply = str(run.get("text") or run.get("result") or reply).strip()
            status = str(run.get("status") or "")
            if status and status not in {"FINISHED", "finished"} and not reply:
                raise
        if not reply:
            reply = error or "Cursor API returned no reply."
        _finish(key, reply, error)
    except Exception as exc:
        _finish(key, f"Cursor agent failed: {exc}", str(exc))


def start_message(message: str, board: str = "", model: str = "") -> dict:
    text = message.strip()
    if not text:
        raise ValueError("Write a message first.")
    if len(text) > 4000:
        raise ValueError("Message is too long.")
    key = session_key(board)
    with LOCK:
        session = _session(key)
        if session["busy"]:
            raise RuntimeError("Cursor agent is already working on this project.")
        if sum(1 for item in SESSIONS.values() if item["busy"]) >= MAX_BUSY:
            raise RuntimeError("The editor is already running the maximum number of agent sessions.")
        if len(session["messages"]) >= MAX_MESSAGES:
            raise ValueError("This project chat is full.")
        session["busy"] = True
        session["error"] = ""
        session["phase"] = "starting"
        session["messages"].append({"role": "user", "text": text, "at": _now()})
        _save()
    backend = chat_backend()
    if not backend:
        with LOCK:
            session = _session(key)
            session["busy"] = False
            session["phase"] = ""
            if session["messages"] and session["messages"][-1].get("role") == "user":
                session["messages"].pop()
            _save()
        raise RuntimeError("Install the Cursor agent, or add a Cursor API key.")
    chosen = model.strip()
    if chosen and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", chosen):
        with LOCK:
            session = _session(key)
            session["busy"] = False
            session["phase"] = ""
            if session["messages"] and session["messages"][-1].get("role") == "user":
                session["messages"].pop()
            _save()
        raise ValueError("Choose a model from the list.")
    board_name = key if key != "_workspace" else ""
    if backend == "local":
        thread = threading.Thread(target=_run_agent, args=(key, text, board_name), name=f"pcb-chat-{key}", daemon=True)
    else:
        thread = threading.Thread(target=_run_api, args=(key, text, board_name, model.strip()), name=f"pcb-chat-{key}", daemon=True)
    thread.start()
    return snapshot(board)


_load()
