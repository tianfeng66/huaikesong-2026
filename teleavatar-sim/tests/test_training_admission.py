"""Training admission cannot be granted by numeric stability alone."""
from pathlib import Path
import subprocess
import sys
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]


def test_training_rejected_when_contact_audit_failed() -> None:
    # Given: the real failed v2 audit and its corresponding model.
    script = ROOT / "scripts/check_training_admission.py"
    assert script.exists(), "Admission checker must exist before training is enabled"
    # When: a caller requests permission to train.
    result = subprocess.run([sys.executable, "-I", str(script),
                             str(ROOT / "outputs/scene-v2.xml"),
                             str(ROOT / "outputs/physics-audit-v2.json")],
                            capture_output=True, check=False)
    # Then: a nonzero result blocks training even though numeric tests passed.
    assert result.returncode == 2


def test_asset_change_invalidates_admission_when_xml_unchanged(tmp_path: Path) -> None:
    # Given: a passed audit for a model that references a separately stored mesh.
    mesh = tmp_path / "part.obj"
    mesh.write_text("old geometry")
    scene = tmp_path / "model.xml"
    scene.write_text('<mujoco><asset><mesh file="part.obj"/></asset></mujoco>')
    report = tmp_path / "audit.json"
    report.write_text(json.dumps({
        "model_sha256": hashlib.sha256(scene.read_bytes()).hexdigest(),
        "asset_sha256": {str(mesh): hashlib.sha256(mesh.read_bytes()).hexdigest()},
        "physics_smoke_passed": True, "training_qualified": True,
    }))
    mesh.write_text("changed geometry")
    # When: admission is checked after only the asset changed.
    result = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/check_training_admission.py"),
                             str(scene), str(report)], capture_output=True, check=False)
    # Then: unchanged XML must not permit stale asset qualification.
    assert result.returncode == 2
