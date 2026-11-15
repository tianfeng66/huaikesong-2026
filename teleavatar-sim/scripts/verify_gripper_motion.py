# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "typer"]
# ///
# Run: uv run scripts/verify_gripper_motion.py SCENE REPORT
"""Reject grippers that satisfy penetration tolerance but cannot move."""
import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np
import typer


def main(scene: Path, report: Path) -> None:
    """Measure a five-second source-joint command without contact bypasses."""
    model = mujoco.MjModel.from_xml_path(str(scene.resolve()))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    if int(model.opt.disableflags):
        raise typer.BadParameter("Physics disable flags must be zero")
    names = ("lg_joint2", "rg_joint2")
    target = -0.25
    for name in names:
        data.ctrl[model.actuator(name).id] = target
    deepest = 0.0
    finite = True
    for _ in range(round(5.0 / model.opt.timestep)):
        mujoco.mj_step(model, data)
        mujoco.mj_forward(model, data)
        deepest = min(deepest, min((float(c.dist) for c in data.contact), default=0))
        finite &= bool(np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all())
    rows = []
    for name in names:
        joint = model.joint(name).id
        actual = float(data.qpos[model.jnt_qposadr[joint]])
        rows.append({"joint": name, "target_rad": target, "actual_rad": actual,
                     "tracking_error_rad": abs(actual - target),
                     "actuator_force": float(data.actuator_force[model.actuator(name).id])})
    checks = {"finite": finite, "penetration": deepest >= -0.002,
              "joint_tracking": all(row["tracking_error_rad"] <= 0.02 for row in rows),
              "warnings": not bool(np.any(data.warning.number))}
    passed = all(checks.values())
    result = {"model_sha256": hashlib.sha256(scene.read_bytes()).hexdigest(),
              "scope": "five-second simultaneous joint2 command only; not grasp qualification",
              "checks": checks, "passed": passed, "minimum_distance_m": deepest,
              "results": rows, "time": float(data.time)}
    with report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print(json.dumps(result, indent=2))
    if not passed:
        raise typer.Exit(1)


if __name__ == "__main__":
    typer.run(main)
