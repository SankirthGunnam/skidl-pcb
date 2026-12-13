"""FastAPI editor for the SKiDL PCB watchdog."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from skidl_pcb.agent_chat import snapshot as chat_snapshot, start_message
from skidl_pcb.projects import create_project
from skidl_pcb.watch import (
    BOARD_NAME,
    BOARDS,
    HOST,
    PID_PATH,
    PORT,
    STATE,
    WATCH_DIR,
    WEB_DIR,
    _append_feedback,
    _feedback_notes,
    _now,
    _set_feedback_status,
    watch_loop,
)

MAX_BODY = 20000


class NoCacheMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response


class ProjectBody(BaseModel):
    name: str = Field(default="", max_length=40)


class ChatBody(BaseModel):
    message: str = Field(default="", max_length=4000)
    board: str = Field(default="", max_length=80)


class FeedbackBody(BaseModel):
    board: str = Field(default="", max_length=80)
    text: str = Field(default="", max_length=2000)
    severity: str = Field(default="note", max_length=20)


class FeedbackStatusBody(BaseModel):
    id: str = Field(default="", max_length=80)
    status: str = Field(default="", max_length=20)


def _valid_board(name: str) -> bool:
    return bool(name) and name != "template" and all(char in BOARD_NAME for char in name)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    PID_PATH.write_text(str(os.getpid()) + "\n")
    thread = threading.Thread(target=watch_loop, name="pcb-watch", daemon=True)
    thread.start()
    yield


app = FastAPI(title="SKiDL PCB", version="0.2.0", lifespan=lifespan)
app.add_middleware(NoCacheMiddleware)
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.exception_handler(HTTPException)
async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return JSONResponse({"detail": detail}, status_code=exc.status_code)


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    page = WEB_DIR / "index.html"
    if not page.is_file():
        raise HTTPException(500, "viewer page missing")
    return HTMLResponse(page.read_text(encoding="utf-8"))


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "skidl-pcb", "port": PORT}


@app.get("/api/status")
def status() -> dict:
    return STATE.snapshot()


@app.get("/api/stream")
async def stream() -> StreamingResponse:
    async def events() -> AsyncIterator[str]:
        last = None
        while True:
            payload = json.dumps(STATE.snapshot())
            if payload != last:
                yield f"event: status\ndata: {payload}\n\n"
                last = payload
            await asyncio.sleep(1)

    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/api/chat")
def get_chat(board: str = Query(default="")) -> dict:
    try:
        return chat_snapshot(board)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/feedback")
def get_feedback(board: str | None = Query(default=None)) -> dict:
    if board and not _valid_board(board):
        raise HTTPException(400, "unknown board")
    return {"notes": _feedback_notes(board)}


@app.get("/view/{board}/{filename}")
def view_file(board: str, filename: str) -> FileResponse:
    if not _valid_board(board) or not filename or "/" in filename or filename in {".", ".."}:
        raise HTTPException(404, "not found")
    target = (WATCH_DIR / board / filename).resolve()
    root = (WATCH_DIR / board).resolve()
    if not target.is_file() or target.parent != root:
        raise HTTPException(404, "not found")
    media = "image/png" if target.suffix == ".png" else "image/svg+xml"
    return FileResponse(target, media_type=media)


@app.post("/api/projects")
def post_project(body: ProjectBody) -> dict:
    name = body.name.strip()
    try:
        create_project(name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"name": name}


@app.post("/api/chat")
def post_chat(body: ChatBody) -> dict:
    try:
        return start_message(body.message, body.board)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/feedback")
def post_feedback(body: FeedbackBody) -> dict:
    board = body.board.strip()
    text = body.text.strip()
    severity = body.severity.lower()
    if not _valid_board(board) or not (BOARDS / board / "board.py").is_file():
        raise HTTPException(400, "unknown board")
    if not text:
        raise HTTPException(400, "note text required")
    if severity not in {"error", "warning", "info", "note"}:
        severity = "note"
    note = {
        "id": f"{int(time.time() * 1000)}-{os.getpid()}",
        "at": _now(),
        "board": board,
        "severity": severity,
        "text": text,
        "status": "open",
    }
    _append_feedback(note)
    return note


@app.post("/api/feedback/status")
def post_feedback_status(body: FeedbackStatusBody) -> dict:
    if body.status not in {"open", "done"}:
        raise HTTPException(400, "invalid status")
    note = _set_feedback_status(body.id, body.status)
    if note is None:
        raise HTTPException(404, "note not found")
    return note


def serve() -> None:
    import uvicorn

    print(f"PCB watchdog GUI: http://{HOST}:{PORT}", flush=True)
    uvicorn.run(
        "skidl_pcb.app:app",
        host=HOST,
        port=PORT,
        log_level="info",
        reload=False,
    )
