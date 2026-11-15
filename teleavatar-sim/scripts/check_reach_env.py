# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "gymnasium", "typer"]
# ///
# Run: uv run scripts/check_reach_env.py PROJECT SCENE
"""Exercise the authored reach environment, never disable physical safeguards."""
import runpy
from pathlib import Path

import numpy as np
import typer
from gymnasium.utils.env_checker import check_env


def main(project: Path, scene: Path) -> None:
    """Run API checks and bounded random rollouts; not a learning claim."""
    module = runpy.run_path(str(project / "src/reach_env.py"))
    env = module["ReachEnv"](scene)
    check_env(env, skip_render_check=True)
    lengths = []
    failures = 0
    successes = 0
    for seed in range(10):
        observation, info = env.reset(seed=seed)
        env.action_space.seed(seed)
        for step in range(250):
            observation, reward, terminated, truncated, info = env.step(env.action_space.sample())
            if not np.isfinite(observation).all() or not np.isfinite(reward):
                raise FloatingPointError("Nonfinite rollout")
            if terminated or truncated:
                lengths.append(step + 1)
                failures += int(info["collision_failure"])
                successes += int(info["is_success"])
                break
    env.close()
    print({"api_check": "passed", "random_episode_lengths": lengths,
           "collision_failures": failures, "random_successes": successes,
           "learned_policy": False})
    if failures:
        raise typer.Exit(2)


if __name__ == "__main__":
    typer.run(main)
