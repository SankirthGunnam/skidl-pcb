"""Generate ERC, netlist, schematic, and PCB files for one board directory."""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from skidl_pcb.env import (
    KICAD_FOOTPRINT_DIR,
    PROJECT_ROOT,
    SYSTEM_PYTHON,
    VENV_SITE,
    configure_kicad,
)


def board_output_dir(board_dir: Path) -> Path:
    """Generated KiCad files for one board live in boards/<name>/kicad."""
    return board_dir / "kicad"


def _install_track_rule(pcb_path: Path) -> None:
    """Include the shared bend check in KiCad's own DRC and the live watchdog."""
    path = pcb_path.with_suffix(".kicad_dru")
    rules = path.read_text() if path.exists() else "(version 1)\n"
    name = "No acute track joints"
    if re.search(rf'(?m)^\s*\(rule\s+"{name}"', rules):
        return
    header = re.search(r"(?m)^\s*\(version\s+\d+\s*\)", rules)
    if not header:
        raise ValueError(f"Missing KiCad rule file version in {path}")
    # KiCad evaluates later rules first. Leave any board-specific rules in place.
    rule = (f'\n\n(rule "{name}"\n'
            '  (condition "A.Layer == B.Layer")\n'
            '  (constraint track_angle (min 90)))\n')
    path.write_text(rules[:header.end()] + rule + rules[header.end():])


def _load_board(board_dir: Path):
    board_py = board_dir / "board.py"
    if not board_py.is_file():
        raise SystemExit(f"No board.py in {board_dir}")

    sys.path.insert(0, str(PROJECT_ROOT))
    sys.path.insert(0, str(board_dir))
    spec = importlib.util.spec_from_file_location(f"board_{board_dir.name}", board_py)
    if spec is None or spec.loader is None:
        raise SystemExit(f"Could not load {board_py}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "build"):
        raise SystemExit(f"{board_py} must define build()")
    return module


def _erc_error_count() -> int:
    import skidl

    return int(skidl.erc_logger.error.count)


def _install_symbol_table(output_dir: Path) -> None:
    """Install the KiCad 9 symbol table used by schematic ERC."""
    symbol_table = Path("/usr/share/kicad/template/sym-lib-table")
    if symbol_table.is_file():
        shutil.copyfile(symbol_table, output_dir / "sym-lib-table")


def _install_footprint_table(output_dir: Path) -> None:
    """Install the footprint table after PCB generation.

    kinet2pcb reads ./fp-lib-table while writing the board, and the KiCad 9
    table format makes that loader fail. Copy it only after the PCB exists.
    """
    footprint_table = Path.home() / ".config" / "kicad" / "9.0" / "fp-lib-table"
    if footprint_table.is_file():
        shutil.copyfile(footprint_table, output_dir / "fp-lib-table")


def _drop_schematic_only_parts() -> None:
    """Remove parts that have no PCB footprint before generate_pcb()."""
    import builtins

    circuit = builtins.default_circuit
    doomed = []
    for part in list(circuit.parts):
        footprint = "" if part.footprint is None else str(part.footprint).strip()
        ref = str(part.ref or "")
        if footprint in {"", ":"} or ref.startswith("#"):
            doomed.append(part)
    for part in doomed:
        circuit -= part


def generate_pcb_file(board_dir: Path, output_dir: Path) -> Path:
    import skidl

    _drop_schematic_only_parts()
    pcb_path = output_dir / f"{board_dir.name}.kicad_pcb"
    # kinet2pcb reads ./fp-lib-table. A KiCad 9 table left by an earlier
    # generation makes that loader fail, so set it aside until the PCB exists.
    table = output_dir / "fp-lib-table"
    stashed = output_dir / ".fp-lib-table.stash"
    if table.is_file():
        if stashed.exists():
            stashed.unlink()
        table.replace(stashed)
    try:
        skidl.generate_pcb(
            file_=str(pcb_path),
            tool=skidl.KICAD9,
            fp_libs=[str(KICAD_FOOTPRINT_DIR)],
        )
    except Exception:
        if stashed.is_file() and not table.exists():
            stashed.replace(table)
        raise
    if stashed.is_file():
        stashed.unlink()
    if not pcb_path.is_file():
        raise SystemExit(f"PCB generation did not write {pcb_path}")
    return pcb_path


def _mark_schematic_only_footprints() -> None:
    """KiCad netlist generation rejects blank footprints. ':' means schematic-only."""
    import builtins

    for part in builtins.default_circuit.parts:
        footprint = "" if part.footprint is None else str(part.footprint).strip()
        if footprint == "":
            part.footprint = ":"


def generate_electrical(board_dir: Path, output_dir: Path, layout_schematic=None) -> None:
    import skidl

    name = board_dir.name
    skidl.ERC()
    if _erc_error_count() > 0:
        raise SystemExit(f"SKiDL ERC reported errors for {name}")

    _mark_schematic_only_footprints()
    from skidl.logger import active_logger

    def render(folder, **options):
        active_logger.error.reset()
        skidl.generate_netlist(file_=str(Path(folder) / f"{name}.net"), tool=skidl.KICAD9)
        if active_logger.error.count:
            raise SystemExit(f"Netlist generation reported errors for {name}")
        active_logger.error.reset()
        skidl.generate_schematic(filepath=str(folder), top_name=name, title=name,
                                 tool=skidl.KICAD9, auto_stub=True, **options)
        if active_logger.error.count:
            raise SystemExit(f"Schematic generation reported errors for {name}")

    if layout_schematic is None:
        render(output_dir)
    else:
        # SKiDL supplies the real symbols, fields and stable component UUIDs.
        # Only publish the custom drawing after KiCad resolves its connectivity.
        import builtins
        from skidl_pcb.schematic import Schematic

        with tempfile.TemporaryDirectory(dir=output_dir) as temporary:
            render(temporary, flatness=1, seed=1)
            path = Path(temporary) / f"{name}.kicad_sch"
            drawing = Schematic(path, builtins.default_circuit)
            layout_schematic(drawing)
            drawing.write_and_check()
            path.with_suffix(".net").replace(output_dir / f"{name}.net")
            path.replace(output_dir / path.name)


def _pcb_env() -> dict[str, str]:
    env = os.environ.copy()
    paths = [str(PROJECT_ROOT), str(VENV_SITE)]
    existing = env.get("PYTHONPATH", "")
    if existing:
        paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env.setdefault("KICAD9_SYMBOL_DIR", "/usr/share/kicad/symbols")
    env.setdefault("KICAD9_FOOTPRINT_DIR", "/usr/share/kicad/footprints")
    return env


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate KiCad files from a SKiDL board.")
    parser.add_argument("board", help="Board directory, for example boards/smoke")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--pcb",
        action="store_true",
        help="Generate only the PCB. Used by the system Python that can import pcbnew.",
    )
    modes.add_argument("--electrical-only", action="store_true",
                       help="Generate ERC, netlist, and schematic without replacing the PCB.")
    args = parser.parse_args(argv)

    board_dir = Path(args.board)
    if not board_dir.is_absolute():
        board_dir = (Path.cwd() / board_dir).resolve()
    if not board_dir.is_dir():
        raise SystemExit(f"Board directory not found: {board_dir}")

    output_dir = board_output_dir(board_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # SKiDL writes ERC logs, run logs, and backup libraries into the cwd.
    # Keep those board-specific files inside this board's output folder.
    os.chdir(output_dir)

    configure_kicad()
    _install_symbol_table(output_dir)
    module = _load_board(board_dir)
    module.build()

    if args.pcb:
        pcb_path = generate_pcb_file(board_dir, output_dir)
        _install_track_rule(pcb_path)
        _install_footprint_table(output_dir)
        print(f"Wrote {pcb_path}")
        return

    generate_electrical(board_dir, output_dir, getattr(module, "layout_schematic", None))
    if args.electrical_only:
        print(f"Generated electrical files for {board_dir.name}: {output_dir}")
        return
    cmd = [str(SYSTEM_PYTHON), "-m", "skidl_pcb.generate", str(board_dir), "--pcb"]
    subprocess.run(cmd, cwd=str(output_dir), env=_pcb_env(), check=True)
    print(f"Generated {board_dir.name}: {output_dir}")


if __name__ == "__main__":
    main()
