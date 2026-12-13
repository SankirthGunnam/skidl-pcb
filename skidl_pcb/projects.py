"""Create board projects from the template."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARDS = ROOT / "boards"
TEMPLATE = BOARDS / "template"
BOARD_NAME = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")


def valid_name(name: str) -> bool:
    return bool(name) and name != "template" and all(char in BOARD_NAME for char in name)


def project_count() -> int:
    if not BOARDS.is_dir():
        return 0
    return sum(1 for path in BOARDS.iterdir() if path.is_dir() and (path / "board.py").is_file() and path.name != "template")


def create_project(name: str) -> Path:
    name = name.strip()
    if not valid_name(name):
        raise ValueError("Use a project name with letters, digits, underscore, or hyphen.")
    if not (TEMPLATE / "board.py").is_file():
        raise ValueError("boards/template/board.py is missing.")
    target = BOARDS / name
    if target.exists():
        raise ValueError(f"Project {name} already exists.")
    shutil.copytree(TEMPLATE, target, ignore=shutil.ignore_patterns("__pycache__", "kicad", "*.pyc"))
    return target
