"""The real native visual episode must load into a PyTorch training batch."""
import runpy
import json
import pytest
from pydantic import ValidationError
from pathlib import Path

import torch
from torch.utils.data import DataLoader

ROOT = Path(__file__).resolve().parents[1]


def test_real_episode_produces_training_batch() -> None:
    # Given: an exported real simulation episode, not generated test images.
    module = ROOT / "src/visual_dataset.py"
    assert module.is_file(), "Native dataset reader missing"
    dataset_class = runpy.run_path(str(module))["VisualEpisode"]
    # When: the standard training loader batches actual files.
    dataset = dataset_class(ROOT / "outputs/external-episode-01")
    batch = next(iter(DataLoader(dataset, batch_size=4, shuffle=False)))
    # Then: image, robot state, and future command chunks have explicit shapes.
    assert len(dataset) == 180
    assert batch["image"].shape == (4, 3, 224, 224)
    assert batch["state"].shape == (4, 22)
    assert batch["action"].shape == (4, 5, 22)
    assert torch.isfinite(batch["image"]).all()
    assert torch.all(batch["image"] >= 0) and torch.all(batch["image"] <= 1)


def test_reader_rejects_nan_action_time(tmp_path: Path) -> None:
    # Given: an action timestamp encoded as NaN in otherwise valid metadata.
    document = json.loads((ROOT / "outputs/external-episode-01/dataset.json").read_text())
    document["records"][0]["action_timestamps"][0] = float("nan")
    (tmp_path / "dataset.json").write_text(json.dumps(document))
    reader = runpy.run_path(str(ROOT / "src/visual_dataset.py"))["VisualEpisode"]
    # When/Then: nonfinite time is refused at the boundary.
    with pytest.raises(ValidationError):
        reader(tmp_path)


def test_reader_rejects_misaligned_commands(tmp_path: Path) -> None:
    # Given: a real episode whose first action timestamp has been shifted.
    document = json.loads((ROOT / "outputs/external-episode-01/dataset.json").read_text())
    document["records"][0]["action_timestamps"][0] += 0.1
    (tmp_path / "dataset.json").write_text(json.dumps(document))
    reader = runpy.run_path(str(ROOT / "src/visual_dataset.py"))["VisualEpisode"]
    # When/Then: loading rejects temporal misalignment.
    with pytest.raises(ValidationError):
        reader(tmp_path)


def test_reader_rejects_image_outside_episode(tmp_path: Path) -> None:
    # Given: metadata pointing outside the episode folder.
    document = json.loads((ROOT / "outputs/external-episode-01/dataset.json").read_text())
    document["records"][0]["images"]["external_fixed"] = "../outside.png"
    (tmp_path / "dataset.json").write_text(json.dumps(document))
    reader = runpy.run_path(str(ROOT / "src/visual_dataset.py"))["VisualEpisode"]
    dataset = reader(tmp_path)
    # When/Then: reading the frame refuses the path, even if such a file exists.
    with pytest.raises(PermissionError):
        dataset[0]
