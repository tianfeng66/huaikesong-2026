# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "gymnasium", "typer"]
# ///
# Run: uv run scripts/evaluate_ik.py PROJECT SCENE REPORT
"""Diagnostic Jacobian controller for reachability, not a learned policy."""
import json
import runpy
from pathlib import Path

import mujoco
import numpy as np
import typer


def main(project: Path, scene: Path, report: Path) -> None:
    """Test targets using a damped least-squares controller through physics."""
    namespace = runpy.run_path(str(project / "src/reach_env.py"))
    env = namespace["ReachEnv"](scene)
    results = []
    for seed in range(10000, 10010):
        _, info = env.reset(seed=seed)
        initial = info["distance"]
        for step in range(250):
            jacobian = np.zeros((3, env.model.nv))
            rotation = np.zeros((3, env.model.nv))
            mujoco.mj_jacBody(env.model, env.data, jacobian, rotation, env.tip)
            jacobian = jacobian[:, env.vadr]
            error = env.target - env.data.xpos[env.tip]
            dq = jacobian.T @ np.linalg.solve(jacobian @ jacobian.T + 0.001 * np.eye(3), error)
            action = np.clip(dq / 0.01, -1, 1).astype(np.float32)
            _, _, terminated, truncated, info = env.step(action)
            if terminated or truncated:
                break
        results.append({"seed": seed, "initial_distance": initial, "final_distance": info["distance"],
                        "success": info["is_success"], "physics_failure": info["collision_failure"],
                        "steps": step + 1})
    env.close()
    with report.open("x", encoding="utf-8") as handle:
        json.dump({"controller": "jacobian_not_learned", "episodes": results}, handle, indent=2)
    print(f"Jacobian diagnostic: {sum(r['success'] for r in results)}/10; failures={sum(r['physics_failure'] for r in results)}")


if __name__ == "__main__":
    typer.run(main)
