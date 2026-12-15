"""FastAPI editor for the SKiDL PCB watchdog."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from skidl_pcb.access import limit_writes, require_viewer
from skidl_pcb.agent_chat import snapshot as chat_snapshot, start_message
from skidl_pcb.cursor_api import api_key, list_models
from skidl_pcb.projects import board_dir, create_project, project_count
from skidl_pcb.watch import (
    BOARD_NAME,
    BOARDS,
    HOST,
    PID_PATH,
    PORT,
    PREVIEW_DIR,
    STATE,
    WATCH_DIR,
    WEB_DIR,
    _append_feedback,
    _feedback_notes,
    _now,
    _set_feedback_status,
    note_count,
    check_boards,
    watch_loop,
)

MAX_PROJECTS = 40
MAX_NOTES = 500


OPEN_PATHS = {"/api/health", "/favicon.ico"}


class NoCacheMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path not in OPEN_PATHS and not path.startswith("/static/"):
            try:
                require_viewer(request)
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, str) else "Sign in required."
                return JSONResponse({"detail": detail}, status_code=exc.status_code)
        response = await call_next(request)
        if path.startswith("/api/") or path.startswith("/view/"):
            response.headers["Cache-Control"] = "private, no-store"
        else:
            response.headers["Cache-Control"] = "no-store"
        return response


class ProjectBody(BaseModel):
    name: str = Field(default="", max_length=40)


class ChatBody(BaseModel):
    message: str = Field(default="", max_length=4000)
    board: str = Field(default="", max_length=80)
    model: str = Field(default="", max_length=80)


class FeedbackBody(BaseModel):
    board: str = Field(default="", max_length=80)
    text: str = Field(default="", max_length=2000)
    severity: str = Field(default="note", max_length=20)


class FeedbackStatusBody(BaseModel):
    id: str = Field(default="", max_length=80)
    status: str = Field(default="", max_length=20)


def _valid_board(name: str) -> bool:
    return bool(name) and name != "template" and all(char in BOARD_NAME for char in name)


def viewer(request: Request) -> dict:
    return require_viewer(request)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        WATCH_DIR.mkdir(parents=True, exist_ok=True)
        PID_PATH.write_text(str(os.getpid()) + "\n")
    except OSError:
        pass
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
def index(request: Request) -> HTMLResponse:
    require_viewer(request)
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
def status(_viewer: dict = Depends(viewer)) -> dict:
    return STATE.snapshot()


@app.get("/api/stream")
async def stream(_viewer: dict = Depends(viewer)) -> StreamingResponse:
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
def get_chat(board: str = Query(default=""), _viewer: dict = Depends(viewer)) -> dict:
    try:
        return chat_snapshot(board)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/models")
def get_models(_viewer: dict = Depends(viewer)) -> dict:
    if not api_key():
        return {"models": []}
    try:
        return {"models": list_models()}
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/feedback")
def get_feedback(board: str | None = Query(default=None), _viewer: dict = Depends(viewer)) -> dict:
    if board and not _valid_board(board):
        raise HTTPException(400, "unknown board")
    return {"notes": _feedback_notes(board)}


@app.get("/view/{board}/{filename}")
def view_file(board: str, filename: str, _viewer: dict = Depends(viewer)) -> FileResponse:
    if not _valid_board(board) or not filename or "/" in filename or filename in {".", ".."}:
        raise HTTPException(404, "not found")
    target = None
    for folder in (WATCH_DIR / board, PREVIEW_DIR / board):
        candidate = (folder / filename).resolve()
        root = folder.resolve()
        if candidate.is_file() and candidate.parent == root:
            target = candidate
            break
    if target is None:
        raise HTTPException(404, "not found")
    suffix = target.suffix.lower()
    if suffix == ".svg":
        media = "image/svg+xml"
    elif suffix in {".jpg", ".jpeg"}:
        media = "image/jpeg"
    else:
        media = "image/png"
    return FileResponse(target, media_type=media)


@app.post("/api/projects")
def post_project(body: ProjectBody, current: dict = Depends(viewer)) -> dict:
    limit_writes(current)
    if project_count() >= MAX_PROJECTS:
        raise HTTPException(429, "This editor already has the maximum number of projects.")
    name = body.name.strip()
    try:
        create_project(name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "The project folder could not be created.") from exc
    try:
        check_boards(force=True)
    except OSError:
        pass
    return {"name": name}


@app.post("/api/chat")
def post_chat(body: ChatBody, current: dict = Depends(viewer)) -> dict:
    limit_writes(current)
    try:
        return start_message(body.message, body.board, body.model)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/feedback")
def post_feedback(body: FeedbackBody, current: dict = Depends(viewer)) -> dict:
    limit_writes(current)
    if note_count() >= MAX_NOTES:
        raise HTTPException(429, "This editor already has the maximum number of notes.")
    board = body.board.strip()
    text = body.text.strip()
    severity = body.severity.lower()
    if not _valid_board(board) or board_dir(board) is None:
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
def post_feedback_status(body: FeedbackStatusBody, current: dict = Depends(viewer)) -> dict:
    limit_writes(current)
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
