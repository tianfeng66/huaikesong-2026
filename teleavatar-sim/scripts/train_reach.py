# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "gymnasium", "stable-baselines3", "torch", "typer"]
# ///
# Run: uv run scripts/train_reach.py PROJECT SCENE OUTPUT
"""CPU PPO experiment; evidence distinguishes execution from learning success."""
import hashlib
import json
import runpy
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
import typer
from stable_baselines3 import PPO
from stable_baselines3.common.env_checker import check_env
from stable_baselines3.common.vec_env import DummyVecEnv, VecNormalize


def main(project: Path, scene: Path, output: Path, timesteps: int = 32768) -> None:
    """Evaluate the same held-out seeds before and after learning and reload."""
    if timesteps < 2048 or timesteps > 1000000:
        raise typer.BadParameter("timesteps must be in [2048, 1000000]")
    namespace = runpy.run_path(str(project / "src/reach_env.py"))
    env = namespace["ReachEnv"](scene)
    check_env(env)
    evaluation_env = namespace["ReachEnv"](scene)
    output.mkdir(parents=True, exist_ok=False)
    # Run the actual model for 30 simulated seconds before any learning.
    subprocess.run([sys.executable, "-I", str(project / "scripts/validate_physics.py"),
                    str(scene), str(output / "preflight-physics.json"), "--seconds", "30"],
                   check=True)
    env.reset(seed=7)
    source = project / "src/reach_env.py"
    (output / "reach_env_snapshot.py").write_bytes(source.read_bytes())
    (output / "experiment.json").write_text(json.dumps({
        "scene_sha256": hashlib.sha256(scene.read_bytes()).hexdigest(),
        "environment_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "training_seed": 7, "evaluation_seeds": list(range(10000, 10010)),
        "requested_steps": timesteps, "profile": "fixed_tool_reach_not_grasp",
        "device": "cpu", "real_robot_qualified": False,
    }, indent=2), encoding="utf-8")
    torch.set_num_threads(2)
    normalized = VecNormalize(DummyVecEnv([lambda: env]), norm_obs=True, norm_reward=True)
    policy = PPO("MlpPolicy", normalized, device="cpu", seed=7, n_steps=1024,
                 batch_size=64, learning_rate=3e-4, verbose=1)
    results = []
    for phase in ("untrained", "trained_reloaded"):
        if phase == "trained_reloaded":
            policy.learn(total_timesteps=timesteps)
            policy.save(output / "ppo_reach")
            normalized.save(output / "normalization.pkl")
            normalized.close()
            fresh = namespace["ReachEnv"](scene)
            normalized = VecNormalize.load(output / "normalization.pkl", DummyVecEnv([lambda: fresh]))
            normalized.training = False
            normalized.norm_reward = False
            policy = PPO.load(output / "ppo_reach", env=normalized, device="cpu")
        episodes = []
        for seed in range(10000, 10010):
            observation, info = evaluation_env.reset(seed=seed)
            initial_distance = info["distance"]
            reward_sum = 0.0
            for step in range(250):
                policy_observation = normalized.normalize_obs(observation.copy())
                action, _ = policy.predict(policy_observation, deterministic=True)
                observation, reward, terminated, truncated, info = evaluation_env.step(np.asarray(action, dtype=np.float32))
                reward_sum += reward
                if terminated or truncated:
                    break
            episodes.append({"seed": seed, "steps": step + 1, "initial_distance": initial_distance,
                             "final_distance": info["distance"], "success": info["is_success"],
                             "physics_failure": info["collision_failure"], "return": reward_sum})
        results.append({"phase": phase, "episodes": episodes})
        (output / "evaluation.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(phase, "successes", sum(e["success"] for e in episodes), "of", len(episodes), flush=True)
        if any(e["physics_failure"] for e in episodes):
            evaluation_env.close()
            env.close()
            raise typer.Exit(2)
    evaluation_env.close()
    env.close()


if __name__ == "__main__":
    typer.run(main)
