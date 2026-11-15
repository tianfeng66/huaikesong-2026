"""Typed native simulation episode reader. Not a LeRobot adapter."""
import math
from pathlib import Path
from typing import TypedDict

import numpy as np
import torch
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator
from torch.utils.data import Dataset


class Frame(BaseModel):
    """Validate frame/action alignment at the data boundary."""

    model_config = ConfigDict(frozen=True)
    timestamp: float = Field(ge=0, allow_inf_nan=False)
    images: dict[str, str]
    state: tuple[float, ...]
    action_chunk: tuple[tuple[float, ...], ...]
    action_timestamps: tuple[float, ...]

    @model_validator(mode="after")
    def aligned(self) -> "Frame":
        if len(self.state) != 22 or len(self.action_chunk) != 5:
            raise ValueError("Expected 22 robot states and five command rows")
        if any(len(row) != 22 for row in self.action_chunk):
            raise ValueError("Each command must have 22 controls")
        values = (*self.state, *(v for row in self.action_chunk for v in row))
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Nonfinite training values")
        expected = np.arange(5) * 0.02 + self.timestamp
        if len(self.action_timestamps) != 5 or not np.allclose(self.action_timestamps, expected):
            raise ValueError("Action timestamps are not aligned with the observation")
        return self


class Episode(BaseModel):
    """Native episode metadata; retains language instruction."""

    model_config = ConfigDict(frozen=True)
    task: str
    episode_success: bool
    action_names: tuple[str, ...]
    records: tuple[Frame, ...]


class Sample(TypedDict):
    image: torch.Tensor
    state: torch.Tensor
    action: torch.Tensor
    instruction: str


class VisualEpisode(Dataset[Sample]):
    """Load RGB observations and command chunks; exclude object ground truth."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.episode = Episode.model_validate_json((self.root / "dataset.json").read_text(encoding="utf-8"))
        if len(self.episode.action_names) != 22:
            raise ValueError("Unexpected action schema")

    def __len__(self) -> int:
        return len(self.episode.records)

    def __getitem__(self, index: int) -> Sample:
        frame = self.episode.records[index]
        path = (self.root / frame.images["external_fixed"]).resolve()
        if not path.is_relative_to(self.root):
            raise PermissionError(path)
        with Image.open(path) as image:
            pixels = np.array(image.convert("RGB"), dtype=np.float32) / 255.0
        return {"image": torch.from_numpy(pixels.transpose(2, 0, 1).copy()),
                "state": torch.tensor(frame.state, dtype=torch.float32),
                "action": torch.tensor(frame.action_chunk, dtype=torch.float32),
                "instruction": self.episode.task}
