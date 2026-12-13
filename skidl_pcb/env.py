"""KiCad 9 paths and SKiDL setup for this machine."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
KICAD_SYMBOL_DIR = Path("/usr/share/kicad/symbols")
KICAD_FOOTPRINT_DIR = Path("/usr/share/kicad/footprints")
SYSTEM_PYTHON = Path("/usr/bin/python3")
VENV_PYTHON = PROJECT_ROOT / ".venv" / "bin" / "python"
VENV_SITE = PROJECT_ROOT / ".venv" / "lib" / "python3.12" / "site-packages"


def configure_kicad() -> None:
    """Point SKiDL at the local KiCad 9 libraries. Call before creating parts."""
    # SKiDL imports with KiCad 10 as the default tool, so those paths must
    # exist before the first import. The project then switches to KiCad 9.
    os.environ.setdefault("KICAD9_SYMBOL_DIR", str(KICAD_SYMBOL_DIR))
    os.environ.setdefault("KICAD9_FOOTPRINT_DIR", str(KICAD_FOOTPRINT_DIR))
    os.environ.setdefault("KICAD10_SYMBOL_DIR", str(KICAD_SYMBOL_DIR))
    os.environ.setdefault("KICAD10_FOOTPRINT_DIR", str(KICAD_FOOTPRINT_DIR))
    os.environ.setdefault("KICAD_SYMBOL_DIR", str(KICAD_SYMBOL_DIR))

    import skidl

    skidl.set_default_tool(skidl.KICAD9)
    skidl.lib_search_paths[skidl.KICAD9] = [".", str(KICAD_SYMBOL_DIR)]
    skidl.config.pickle_dir = str(PROJECT_ROOT / ".skidl" / "lib_pickle_dir")
    Path(skidl.config.pickle_dir).mkdir(parents=True, exist_ok=True)
