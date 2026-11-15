# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "typer"]
# ///
# Run: uv run scripts/record_episode.py outputs/scene.xml outputs/episode-001
"""Record diagnostic simulation episodes, never mislabeled grasp demonstrations."""
import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np
import typer


def main(scene: Path, destination: Path, steps: int = 250, seed: int = 0) -> None:
    """Record pre-action state, command and next-state at 50 Hz."""
    if steps < 1 or steps > 100000:
        raise typer.BadParameter("steps must be between 1 and 100000")
    model = mujoco.MjModel.from_xml_path(str(scene.resolve()))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    destination.mkdir(parents=True, exist_ok=False)
    rng = np.random.default_rng(seed)
    home = data.ctrl.copy()
    phase = rng.uniform(0, 2 * np.pi, model.nu)
    qpos = np.zeros((steps, model.nq))
    qvel = np.zeros((steps, model.nv))
    action = np.zeros((steps, model.nu))
    next_qpos = np.zeros((steps, model.nq))
    timestamp = np.zeros(steps)
    initial = data.qpos.copy()
    for index in range(steps):
        qpos[index] = data.qpos
        qvel[index] = data.qvel
        timestamp[index] = data.time
        data.ctrl[:] = np.clip(home + 0.01 * np.sin(data.time + phase),
                               model.actuator_ctrlrange[:, 0], model.actuator_ctrlrange[:, 1])
        action[index] = data.ctrl
        mujoco.mj_step(model, data, nstep=10)
        next_qpos[index] = data.qpos
    finite = bool(np.isfinite(qpos).all() and np.isfinite(qvel).all()
                  and np.isfinite(next_qpos).all())
    np.savez_compressed(destination / "trajectory.npz", timestamp=timestamp,
                        qpos=qpos, qvel=qvel, action=action, next_qpos=next_qpos,
                        initial_qpos=initial)
    metadata = {
        "schema": "ta2.diagnostic.v1", "task": "joint_diagnostic", "seed": seed,
        "success": None, "task_evaluated": False, "finite": finite,
        "physics_timestep": model.opt.timestep, "control_dt": 10 * model.opt.timestep,
        "mujoco_version": mujoco.__version__,
        "model_sha256": hashlib.sha256(scene.read_bytes()).hexdigest(),
        "actions": [model.actuator(i).name for i in range(model.nu)],
        "joints": [model.joint(i).name for i in range(model.njnt)],
        "qpos_addresses": model.jnt_qposadr.tolist(),
        "dof_addresses": model.jnt_dofadr.tolist(),
        "calibrated": False, "lerobot_compatible": False,
        "state_alignment": "qpos/qvel precede action; next_qpos follows ten physics steps",
    }
    (destination / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Recorded {steps} ticks to {destination}; finite={finite}; task success NOT evaluated")


if __name__ == "__main__":
    typer.run(main)
