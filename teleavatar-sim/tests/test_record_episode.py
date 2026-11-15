"""End-to-end recording contract, including overwrite protection."""
from pathlib import Path
import json
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def test_episode_records_aligned_arrays_when_cli_runs(tmp_path: Path) -> None:
    # Given: a diagnostic recording destination.
    script = ROOT / "scripts/record_episode.py"
    assert script.exists(), "Recorder not implemented"
    target = tmp_path / "episode"
    # When: the CLI records twenty control ticks.
    subprocess.run([sys.executable, "-I", str(script), str(ROOT / "outputs/scene.xml"),
                    str(target), "--steps", "20"], check=True)
    # Then: actions and observations share timestamps and are not labeled successful.
    with np.load(target / "trajectory.npz") as data:
        assert data["action"].shape[0] == 20
        assert data["qpos"].shape[0] == 20
        assert np.allclose(np.diff(data["timestamp"]), 0.02)
        assert np.isfinite(data["qpos"]).all()
    metadata = json.loads((target / "metadata.json").read_text())
    assert metadata["success"] is None
    assert metadata["task"] == "joint_diagnostic"


def test_cli_refuses_overwrite_when_directory_exists(tmp_path: Path) -> None:
    # Given: existing data which must not be replaced.
    script = ROOT / "scripts/record_episode.py"
    assert script.exists(), "Recorder not implemented"
    marker = tmp_path / "marker"
    marker.write_text("preserve")
    # When: recording targets that directory.
    result = subprocess.run([sys.executable, "-I", str(script),
                             str(ROOT / "outputs/scene.xml"), str(tmp_path), "--steps", "1"],
                            capture_output=True, check=False)
    # Then: it fails without touching the data.
    assert result.returncode != 0
    assert marker.read_text() == "preserve"
