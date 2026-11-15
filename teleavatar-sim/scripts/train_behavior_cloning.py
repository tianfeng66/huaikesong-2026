# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "torch", "mujoco", "typer"]
# ///
# Run: uv run scripts/train_behavior_cloning.py EPISODE OUTPUT
"""Train a compact state-to-action behavior cloning baseline."""
import json
from pathlib import Path

import numpy as np
import torch
import typer


def main(episode: Path, output: Path, epochs: int = 300) -> None:
    """Fit on recorded observations and hold out the final 20 percent by time."""
    with np.load(episode / "trajectory.npz", allow_pickle=False) as data:
        qpos = data["qpos"].astype(np.float32)
        qvel = data["qvel"].astype(np.float32)
        action = data["action"].astype(np.float32)
    inputs = np.concatenate((qpos[:, :22], qvel[:, :22]), axis=1)
    split = int(len(inputs) * 0.8)
    mean, scale = inputs[:split].mean(0), inputs[:split].std(0) + 1e-6
    target_mean, target_scale = action[:split].mean(0), action[:split].std(0) + 1e-6
    x = torch.tensor((inputs[:split] - mean) / scale)
    y = torch.tensor((action[:split] - target_mean) / target_scale)
    model = torch.nn.Sequential(torch.nn.Linear(x.shape[1], 128), torch.nn.Tanh(),
                                torch.nn.Linear(128, 128), torch.nn.Tanh(),
                                torch.nn.Linear(128, y.shape[1]))
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    for _ in range(epochs):
        optimizer.zero_grad()
        loss = torch.nn.functional.mse_loss(model(x), y)
        loss.backward()
        optimizer.step()
    output.mkdir(parents=True, exist_ok=False)
    torch.save(model.state_dict(), output / "policy.pt")
    np.savez(output / "normalization.npz", input_mean=mean, input_scale=scale,
             target_mean=target_mean, target_scale=target_scale)
    result = {"train_frames": split, "heldout_frames": len(inputs) - split,
              "epochs": epochs, "train_mse": float(loss.detach()),
              "policy_scope": "recorded expert trajectory; no grasp generalization claimed",
              "task_success": False}
    (output / "training.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    typer.run(main)
