"""Create board projects from the template."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARDS = ROOT / "boards"
TEMPLATE = BOARDS / "template"
BOARD_NAME = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")


def _writable(directory: Path) -> bool:
    from skidl_pcb.watch import directory_writable

    return directory_writable(directory)


def project_store() -> Path:
    if _writable(BOARDS):
        return BOARDS
    from skidl_pcb.watch import STATE_BASE

    store = STATE_BASE / "projects"
    store.mkdir(parents=True, exist_ok=True)
    return store


def iter_board_dirs() -> list[Path]:
    roots = [BOARDS]
    store = project_store()
    if store.resolve() != BOARDS.resolve():
        roots.append(store)
    found: dict[str, Path] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.iterdir():
            if path.is_dir() and (path / "board.py").is_file() and path.name != "template":
                found[path.name] = path
    return [found[name] for name in sorted(found)]


def board_dir(name: str) -> Path | None:
    if not valid_name(name):
        return None
    for path in iter_board_dirs():
        if path.name == name:
            return path
    return None


def valid_name(name: str) -> bool:
    return bool(name) and name != "template" and all(char in BOARD_NAME for char in name)


def project_count() -> int:
    return len(iter_board_dirs())


def create_project(name: str) -> Path:
    name = name.strip()
    if not valid_name(name):
        raise ValueError("Use a project name with letters, digits, underscore, or hyphen.")
    if not (TEMPLATE / "board.py").is_file():
        raise ValueError("boards/template/board.py is missing.")
    if board_dir(name) is not None or (BOARDS / name).exists():
        raise ValueError(f"Project {name} already exists.")
    store = project_store()
    target = store / name
    if target.exists():
        raise ValueError(f"Project {name} already exists.")
    shutil.copytree(TEMPLATE, target, ignore=shutil.ignore_patterns("__pycache__", "kicad", "*.pyc"))
    return target
