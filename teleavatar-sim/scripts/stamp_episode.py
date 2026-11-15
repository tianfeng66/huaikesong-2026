# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# Run: uv run scripts/stamp_episode.py EPISODE VISUAL_DATASET LEROBOT_DATASET
"""Bind a recorded episode and downstream datasets to exact file contents."""
import hashlib
import json
import sys
from pathlib import Path


def digest(path: Path) -> str:
    """Hash assets without loading potentially large files into memory."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main(episode: Path, visual: Path, lerobot: Path) -> None:
    """Write a content inventory; provenance is not calibration evidence."""
    groups = {}
    for label, folder in (("episode", episode), ("visual", visual), ("lerobot", lerobot)):
        groups[label] = {str(path.relative_to(folder)): digest(path)
                         for path in sorted(folder.rglob("*")) if path.is_file()
                         and path.name != "provenance.json"}
    task = json.loads((episode / "closure.json").read_text(encoding="utf-8"))
    images = json.loads((visual / "dataset.json").read_text(encoding="utf-8"))
    manifest = {
        "schema": "ta2.provenance.v1", "files": groups,
        "task_scope": task["scope"], "scripted_task_success": task["task_success"],
        "frame_count": len(images["records"]),
        "camera_type": images["camera_type"],
        "hardware_calibrated": False, "learned_grasp_policy_validated": False,
        "note": "Local inventory only. External mesh and texture provenance is in the physics audit.",
    }
    with (lerobot / "provenance.json").open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    print("Stamped", sum(len(files) for files in groups.values()), "files; calibration remains pending")


if __name__ == "__main__":
    main(*(Path(value).resolve() for value in sys.argv[1:4]))
