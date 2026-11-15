# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "typer"]
# ///
# Run: uv run scripts/run_lift_test.py SCENE REPORT
"""Execute close-then-lift against a supported free cube; no welds."""
import json
from pathlib import Path

import mujoco
import numpy as np
import typer


def main(scene: Path, report: Path) -> None:
    """Use Jacobian control to close then raise the actual gripper tool body."""
    model = mujoco.MjModel.from_xml_path(str(scene.resolve()))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    tool = model.body("lg_link8").id
    cube = model.body("task_cube").id
    joints = np.array([model.joint(f"armL{i}_joint").id for i in range(1, 8)])
    acts = np.array([model.actuator(f"armL{i}_joint").id for i in range(1, 8)])
    vadr = model.jnt_dofadr[joints]
    grip = model.actuator("lg_joint2").id
    start_cube = None
    max_height = -np.inf
    contact_steps = 0
    for step in range(2500):
        mujoco.mj_forward(model, data)
        if start_cube is None:
            start_cube = data.xpos[cube].copy()
        max_height = max(max_height, float(data.xpos[cube, 2]))
        cube_pos = data.xpos[cube].copy()
        tool_pos = data.xpos[tool].copy()
        if step < 1000:
            goal = cube_pos + np.array([0.0, -0.015, 0.0])
            data.ctrl[grip] = -0.05
        else:
            goal = tool_pos + np.array([0.0, 0.0, 0.10])
            data.ctrl[grip] = -0.5
        jac = np.zeros((3, model.nv))
        rot = np.zeros((3, model.nv))
        mujoco.mj_jacBody(model, data, jac, rot, tool)
        j = jac[:, vadr]
        dq = j.T @ np.linalg.solve(j @ j.T + 0.002 * np.eye(3), goal - tool_pos)
        data.ctrl[acts] = np.clip(data.ctrl[acts] + dq * 0.1,
                                  model.actuator_ctrlrange[acts, 0], model.actuator_ctrlrange[acts, 1])
        mujoco.mj_step(model, data)
        contact_steps += sum("task_cube" in {model.body(model.geom_bodyid[c.geom1]).name,
                                             model.body(model.geom_bodyid[c.geom2]).name}
                             for c in data.contact)
    final = data.xpos[cube].copy()
    result = {"contact_steps": contact_steps, "initial_cube": start_cube.tolist(),
              "final_cube": final.tolist(), "max_height": float(max_height),
              "lift_delta": float(max_height - start_cube[2]),
              "lift_success": bool(max_height - start_cube[2] > 0.03),
              "teleport_or_weld": False}
    with report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print(json.dumps(result, indent=2))
    if not result["lift_success"]:
        raise typer.Exit(1)


if __name__ == "__main__":
    typer.run(main)
