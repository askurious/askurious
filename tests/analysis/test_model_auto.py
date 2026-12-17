"""Audit 2026-10-11 (N15) and the layout of 17.12.2026: "Automatisch anordnen" in "Modell zeichnen"
(app/static/model.js: layered, parts, auto) lays out each part of a model by itself and packs the parts onto the
width; on random models variables never overlap, parts never share room, a relation without a direction stands side
by side and the waypoints of long arrows lie in a gap between their ends (tests/model_auto_cases.js, under Node).
Counting stops after BUDGET steps, so a large model never holds the browser for seconds."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app import study_plan

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="Node is not installed")
def test_auto_layout_keeps_parts_apart_and_is_bounded():
    out = subprocess.run([NODE, str(ROOT / "tests" / "model_auto_cases.js"), str(ROOT / "app" / "static" / "model.js")],
                         capture_output=True, text=True, timeout=120, check=True)
    result = json.loads(out.stdout)
    assert result["models"] == 400 and result["pairs"] > 20 and result["waypoints"] > 100
    assert result["faults"] == []
    assert max(result["heavy_ms"]) < 150  # a few ms on a desktop


def test_auto_layout_has_a_budget():
    src = (ROOT / "app" / "static" / "model.js").read_text(encoding="utf-8")
    assert "var BUDGET = " in src and "spent += steps;" in src and "round < 6 && spent < BUDGET" in src


def test_waypoints_are_kept_only_for_placed_variables():
    raw = {"nodes": {"a": [100, 40], "b": [700, 40]},
           "bends": {"a|b": {"ends": [100, 40, 700, 40], "via": [[400, 40]]},
                     "a|gone": {"ends": [100, 40, 9, 9], "via": [[50, 50]]},
                     "b|a": {"ends": [1, 2, 3], "via": [[1, 1]]},
                     "a|b|c": {"ends": [1, 2, 3, 4], "via": [[1, 1]]}}}
    assert study_plan.layout_of(raw)["bends"] == {"a|b": {"ends": [100, 40, 700, 40], "via": [[400, 40]]}}
    assert study_plan.layout_of({"nodes": {"a": [1, 1]}})["bends"] == {}
