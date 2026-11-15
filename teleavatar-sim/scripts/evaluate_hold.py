# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "gymnasium", "typer"]
# ///
# Run: uv run scripts/evaluate_hold.py PROJECT SCENE REPORT
"""Evaluate doing nothing so trivial goals cannot masquerade as learning."""
import json
import runpy
from pathlib import Path

import numpy as np
import typer


def main(project: Path, scene: Path, report: Path) -> None:
    """Evaluate the same ten held-out seeds used by the PPO experiment."""
    namespace = runpy.run_path(str(project / "src/reach_env.py"))
    env = namespace["ReachEnv"](scene)
    results = []
    for seed in range(10000, 10010):
        _, info = env.reset(seed=seed)
        initial = info["distance"]
        for step in range(250):
            _, _, terminated, truncated, info = env.step(np.zeros(7, dtype=np.float32))
            if terminated or truncated:
                break
        results.append({"seed": seed, "initial_distance": initial,
                        "final_distance": info["distance"], "success": info["is_success"],
                        "physics_failure": info["collision_failure"], "steps": step + 1})
    env.close()
    with report.open("x", encoding="utf-8") as handle:
        json.dump({"policy": "zero_action_hold", "episodes": results}, handle, indent=2)
    print(f"Hold baseline: {sum(row['success'] for row in results)}/{len(results)}")


if __name__ == "__main__":
    typer.run(main)
