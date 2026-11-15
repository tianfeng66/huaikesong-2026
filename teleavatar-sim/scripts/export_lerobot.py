# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["lerobot==0.4.4", "pillow", "numpy"]
# ///
# Run: uv run --python 3.11 scripts/export_lerobot.py INPUT OUTPUT
"""Export a local LeRobot v3 diagnostic dataset; never uploads to a hub.

10 Hz observations retain their full 5x22 command chunk in a custom feature.
This schema needs an explicit policy adapter, not an unmodified TA2 policy.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from lerobot.datasets.lerobot_dataset import LeRobotDataset


def main(source: Path, output: Path) -> None:
    """Create, finalize, then reopen with the actual upstream dataset reader."""
    document = json.loads((source / "dataset.json").read_text(encoding="utf-8"))
    features = {
        "observation.state": {"dtype": "float32", "shape": (22,), "names": document["action_names"]},
        "observation.images.external": {"dtype": "image", "shape": (224, 224, 3),
                                         "names": ["height", "width", "channels"]},
        "action": {"dtype": "float32", "shape": (22,), "names": document["action_names"]},
        "command_chunk": {"dtype": "float32", "shape": (5, 22), "names": None},
    }
    dataset = LeRobotDataset.create(repo_id="local/ta2-fixture-diagnostic", fps=10,
                                   features=features, root=output,
                                   robot_type="ta2_sim_idealized_fixture", use_videos=False)
    for record in document["records"]:
        path = (source / record["images"]["external_fixed"]).resolve()
        if not path.is_relative_to(source.resolve()):
            raise PermissionError(path)
        with Image.open(path) as image:
            pixels = np.array(image.convert("RGB"), dtype=np.uint8)
        chunk = np.asarray(record["action_chunk"], dtype=np.float32)
        dataset.add_frame({"observation.state": np.asarray(record["state"], dtype=np.float32),
                           "observation.images.external": pixels, "action": chunk[0],
                           "command_chunk": chunk, "task": document["task"]})
    dataset.save_episode()
    dataset.finalize()
    loaded = LeRobotDataset(repo_id="local/ta2-fixture-diagnostic", root=output)
    for index in (0, len(loaded) // 2, len(loaded) - 1):
        sample = loaded[index]
        assert tuple(sample["observation.images.external"].shape) == (3, 224, 224)
        assert tuple(sample["command_chunk"].shape) == (5, 22)
    print(f"Upstream reader loaded {len(loaded)} frames. Custom chunk policy adapter still required.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
