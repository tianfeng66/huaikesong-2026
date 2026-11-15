# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "torch", "mujoco", "typer"]
# ///
# Run: uv run scripts/evaluate_bc_rollout.py PROJECT POLICY OUTPUT
"""Closed-loop behavior-cloning rollout on the qualified transfer scene."""
import json
import runpy
from pathlib import Path

import mujoco
import numpy as np
import torch
import typer


def main(project: Path, policy_dir: Path, output: Path) -> None:
    """Run a frozen BC policy through the guarded simulator executor."""
    episode = project / "outputs/transfer-contact-refined-01"
    model = mujoco.MjModel.from_xml_path(str(episode / "scene.xml"))
    data = mujoco.MjData(model)
    runner_type = runpy.run_path(str(project / "src/chunk_executor.py"))["ChunkExecutor"]
    with np.load(policy_dir / "normalization.npz") as norm:
        input_mean = norm["input_mean"]
        input_scale = norm["input_scale"]
        target_mean = norm["target_mean"]
        target_scale = norm["target_scale"]
    network = torch.nn.Sequential(torch.nn.Linear(44, 128), torch.nn.Tanh(),
                                  torch.nn.Linear(128, 128), torch.nn.Tanh(),
                                  torch.nn.Linear(128, 22))
    network.load_state_dict(torch.load(policy_dir / "policy.pt", map_location="cpu", weights_only=True))
    network.eval()
    results = []
    for seed in range(30000, 30020):
        mujoco.mj_resetDataKeyframe(model, data, 0)
        rng = np.random.default_rng(seed)
        cube = model.body("probe_cube").id
        joint = model.joint("probe_free").id
        qadr = model.jnt_qposadr[joint]
        data.qpos[qadr] += rng.uniform(-0.002, 0.002)
        data.qpos[qadr + 1] += rng.uniform(-0.002, 0.002)
        mujoco.mj_forward(model, data)
        initial = data.qpos.copy()
        before = data.xpos[cube].copy()
        lifted = False
        worst = 0.0
        stable = True
        for frame in range(900):
            observation = np.concatenate((data.qpos[:22], data.qvel[:22])).astype(np.float32)
            with torch.inference_mode():
                action = network(torch.tensor((observation - input_mean) / input_scale)).numpy()
            command = np.clip(action * target_scale + target_mean,
                              model.actuator_ctrlrange[:, 0], model.actuator_ctrlrange[:, 1])
            runner_type(model, data).execute(np.tile(command, (5, 1)))
            other = set()
            for c in data.contact:
                worst = min(worst, float(c.dist))
                pair = {int(model.geom_bodyid[c.geom1]), int(model.geom_bodyid[c.geom2])}
                if cube in pair:
                    other.update(pair - {cube})
            lifted |= data.xpos[cube, 2] - before[2] > 0.05
            if frame >= 800:
                stable &= np.linalg.norm(data.xpos[cube, :2] - [0.468, 0.98]) < 0.02
        results.append({"seed": seed, "lifted": bool(lifted), "stable": bool(stable),
                        "moved": float(np.linalg.norm(data.xpos[cube] - before)) > 0.02,
                        "minimum_distance": worst, "finite": bool(np.isfinite(data.qpos).all())})
    passed = [r for r in results if r["lifted"] and r["stable"] and r["moved"]
              and r["minimum_distance"] >= -0.002 and r["finite"]]
    report = {"policy": "behavior_cloning_frozen", "seeds": [30000 + i for i in range(20)],
              "results": results, "successes": len(passed), "total": len(results),
              "learning_gate_passed": len(passed) >= 16, "grasp_transfer_policy": False}
    with output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print({"successes": len(passed), "total": len(results), "learning_gate_passed": report["learning_gate_passed"]})


if __name__ == "__main__":
    typer.run(main)
