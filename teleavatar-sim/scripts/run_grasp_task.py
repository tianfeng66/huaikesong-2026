# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "typer"]
# ///
# Run: uv run scripts/run_grasp_task.py SCENE REPORT
"""Execute a real-contact staged grasp using Jacobian position control."""
import json
from pathlib import Path

import mujoco
import numpy as np
import typer


def main(scene: Path, report: Path) -> None:
    """Approach the cube, close, lift and carry without welds or teleports."""
    model = mujoco.MjModel.from_xml_path(str(scene.resolve()))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    left = model.body("lg_link8").id
    cube = model.body("task_cube").id
    target = model.site("task_target").id
    joints = np.array([model.joint(f"armL{i}_joint").id for i in range(1, 8)])
    actuators = np.array([model.actuator(f"armL{i}_joint").id for i in range(1, 8)])
    qadr = model.jnt_qposadr[joints]
    vadr = model.jnt_dofadr[joints]
    grip = model.actuator("lg_joint2").id
    cube_start = None
    max_height = -np.inf
    contact_steps = 0
    stage_rows = []
    for step in range(4000):
        mujoco.mj_forward(model, data)
        palm = data.xpos[left].copy()
        cube_pos = data.xpos[cube].copy()
        target_pos = data.site_xpos[target].copy()
        if cube_start is None:
            cube_start = cube_pos.copy()
        max_height = max(max_height, float(cube_pos[2]))
        if step < 1000:
            goal = cube_pos + np.array([0.0, -0.035, 0.0])
            data.ctrl[grip] = -0.02
            label = "approach"
        elif step < 2000:
            goal = cube_pos
            data.ctrl[grip] = -0.25
            label = "close"
        elif step < 3000:
            goal = cube_pos + np.array([0.0, 0.0, 0.08])
            data.ctrl[grip] = -0.25
            label = "lift"
        else:
            goal = target_pos + np.array([0.0, 0.0, 0.04])
            data.ctrl[grip] = -0.25
            label = "carry_place"
        jac = np.zeros((3, model.nv))
        rot = np.zeros((3, model.nv))
        mujoco.mj_jacBody(model, data, jac, rot, left)
        jac = jac[:, vadr]
        error = goal - palm
        dq = jac.T @ np.linalg.solve(jac @ jac.T + 0.002 * np.eye(3), error)
        limits = model.actuator_ctrlrange[actuators]
        data.ctrl[actuators] = np.clip(data.ctrl[actuators] + dq * 0.1, limits[:, 0], limits[:, 1])
        mujoco.mj_step(model, data)
        if any("task_cube" in {model.body(model.geom_bodyid[c.geom1]).name,
                               model.body(model.geom_bodyid[c.geom2]).name}
               and {model.body(model.geom_bodyid[c.geom1]).name,
                   model.body(model.geom_bodyid[c.geom2]).name}
               & {"lg_link3", "lg_link4", "lg_link9", "lg_link10"}
               for c in data.contact):
            contact_steps += 1
        if step % 1000 == 999:
            stage_rows.append({"stage": label, "cube": cube_pos.tolist(),
                               "palm": palm.tolist(), "target": target_pos.tolist(),
                               "cube_height": float(cube_pos[2])})
    final = data.xpos[cube].copy()
    checks = {"contact": contact_steps > 20,
              "moved": float(np.linalg.norm(final - cube_start)) > 0.02,
              "lifted": max_height - float(cube_start[2]) > 0.03,
              "placed": float(np.linalg.norm(final[:2] - target_pos[:2])) < 0.05}
    result = {"stages": stage_rows, "contact_steps": contact_steps,
              "initial_cube": cube_start.tolist(), "final_cube": final.tolist(),
              "max_height": float(max_height), "checks": checks,
              "success": all(checks.values()), "teleport_or_weld": False,
              "vla_ready": False}
    with report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print(json.dumps(result, indent=2))
    if not result["success"]:
        raise typer.Exit(1)


if __name__ == "__main__":
    typer.run(main)
