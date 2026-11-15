"""PPO entrypoint rejects an unsafe model before creating an experiment."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_training_stops_when_initial_contact_is_invalid(tmp_path: Path) -> None:
    # Given: the known penetrating robot model.
    output = tmp_path / "run"
    # When: the actual training entrypoint is invoked.
    result = subprocess.run(["uv", "run", str(ROOT / "scripts/train_reach.py"),
                             str(ROOT), str(ROOT / "outputs/scene-v2.xml"), str(output),
                             "--timesteps", "2048"], capture_output=True, check=False)
    # Then: physics rejection prevents any checkpoint or experiment directory.
    assert result.returncode != 0
    assert b"PhysicsQualificationError" in result.stderr
    assert not output.exists()
