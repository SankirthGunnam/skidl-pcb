import json
import subprocess

from skidl_pcb.generate import _install_track_rule
from skidl_pcb.watch import _fingerprint


def test_install_preserves_board_rules_and_triggers_recheck(tmp_path):
    kicad = tmp_path / "kicad"
    kicad.mkdir()
    pcb = kicad / "example.kicad_pcb"
    path = pcb.with_suffix(".kicad_dru")
    custom = '(rule "Wide tracks" (constraint track_width (min 0.3mm)))\n'
    path.write_text("# existing project\n(version 1)\n" + custom)
    before = _fingerprint(tmp_path)
    _install_track_rule(pcb)
    installed = path.read_text()
    assert _fingerprint(tmp_path) != before
    assert installed.startswith("# existing project\n(version 1)")
    assert installed.endswith(custom)
    _install_track_rule(pcb)
    assert path.read_text() == installed


def test_kicad_flags_foldbacks_but_allows_both_diagonal_slopes(tmp_path):
    # Each pair shares one endpoint. Reverse one segment's storage order so
    # this exercises the physical joint, not the sign of a segment vector.
    cases = [
        ("left_bend", 1, -1, "F.Cu"),
        ("right_bend", 1, 1, "F.Cu"),
        ("left_foldback", -1, -1, "F.Cu"),
        ("right_foldback", -1, 1, "F.Cu"),
        ("different_layers", -1, -1, "B.Cu"),
    ]
    pcb = tmp_path / "paths.kicad_pcb"
    elements = []
    for i, (name, dx, dy, layer) in enumerate(cases, 1):
        x, y = 10, i * 5
        elements.extend([
            f'(net {i} "{name}")',
            f'(segment (start {x-2} {y}) (end {x} {y}) (width 0.25) (layer "F.Cu") (net {i}))',
            f'(segment (start {x+dx} {y+dy}) (end {x} {y}) (width 0.25) (layer "{layer}") (net {i}))',
        ])
    pcb.write_text('(kicad_pcb (version 20241229) (generator pcbnew)\n'
                   '(layers (0 "F.Cu" signal) (2 "B.Cu" signal))\n'
                   + "\n".join(elements) + ")\n")
    _install_track_rule(pcb)
    report = tmp_path / "drc.json"
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "-o", str(report), str(pcb)],
                   check=True)
    angles = [v for v in json.loads(report.read_text())["violations"] if v["type"] == "track_angle"]
    nets = {item["description"].split("[")[1].split("]")[0] for v in angles for item in v["items"]}
    assert nets == {"left_foldback", "right_foldback"}
