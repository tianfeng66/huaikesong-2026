"""Qualification gate must reject the known penetrating model."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_gate_rejects_known_penetration_when_running_v2(tmp_path: Path) -> None:
    # Given: the preserved v2 scene with known gripper interpenetration.
    report = tmp_path / "audit.json"
    # When: the qualification CLI checks initial contact and subsequent physics.
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts/validate_physics.py"),
         str(ROOT / "outputs/scene-v2.xml"), str(report), "--seconds", "0.1"],
        capture_output=True, check=False,
    )
    # Then: numerical survival must not turn a penetrating model into a pass.
    evidence = json.loads(report.read_text(encoding="utf-8"))
    assert result.returncode == 1
    assert evidence["checks"]["contact_penetration"] is True
    assert evidence["checks"]["contact_penetration_free"] is False
    assert evidence["physics_smoke_passed"] is False
    assert evidence["training_qualified"] is False
    assert min(p["distance_m"] for p in evidence["samples"][0]["penetrations"]) < -0.04
