# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy"]
# ///
# Run: uv run scripts/replay_perturbations.py EPISODE REPORT
"""Test recorded commands with small object offsets; no policy-learning claim."""
import json
import sys
from pathlib import Path

import mujoco
import numpy as np


def main(episode: Path, report: Path, randomized: bool = False) -> None:
    """Replay at 50 Hz under offsets; verify support and no robot contact."""
    model = mujoco.MjModel.from_xml_path(str(episode / "scene.xml"))
    data = mujoco.MjData(model)
    cube = model.body("probe_cube").id
    joint = model.joint("probe_free").id
    adr = model.jnt_qposadr[joint]
    velocity = model.jnt_dofadr[joint]
    destination = model.body("destination_support").id
    sides = {model.body("lg_link3").id, model.body("lg_link6").id}
    rows = []
    with np.load(episode / "trajectory.npz", allow_pickle=False) as recording:
        commands = recording["action"].copy()
    rng = np.random.default_rng(20261115)
    cases = [(float(x), 0.0, 1.0, 1.0) for x in (-0.002, 0.0, 0.002)]
    if randomized:
        cases = [(float(rng.uniform(-0.005, 0.005)), float(rng.uniform(-0.003, 0.003)),
                  float(rng.uniform(0.5, 1.5)), float(rng.uniform(0.7, 1.3))) for _ in range(20)]
    original_mass = model.body_mass[cube].copy()
    original_inertia = model.body_inertia[cube].copy()
    geom = model.geom("probe_cube_geom").id
    original_friction = model.geom_friction[geom].copy()
    for case_index, (offset, offset_y, mass_factor, friction_factor) in enumerate(cases):
        model.body_mass[cube] = original_mass * mass_factor
        model.body_inertia[cube] = original_inertia * mass_factor
        model.geom_friction[geom] = original_friction * friction_factor
        mujoco.mj_setConst(model, data)
        mujoco.mj_resetDataKeyframe(model, data, 0)
        data.qpos[adr] += offset
        data.qpos[adr + 1] += offset_y
        mujoco.mj_forward(model, data)
        initial_height = float(data.xpos[cube, 2])
        lifted = False
        stable = True
        worst = 0.0
        for step in range(18000):
            data.ctrl[:] = commands[step // 20]
            mujoco.mj_step(model, data)
            mujoco.mj_forward(model, data)
            other = set()
            for c in data.contact:
                worst = min(worst, float(c.dist))
                pair = {int(model.geom_bodyid[c.geom1]), int(model.geom_bodyid[c.geom2])}
                if cube in pair:
                    other.update(pair - {cube})
            lifted |= sides.issubset(other) and data.xpos[cube, 2] - initial_height > 0.05
            if step >= 16000:
                stable &= (other == {destination}
                           and np.linalg.norm(data.xpos[cube, :2] - [0.468, 0.98]) < 0.02
                           and np.linalg.norm(data.qvel[velocity:velocity + 3]) < 0.01)
        passed = bool(lifted and stable and worst >= -0.002 and not np.any(data.warning.number))
        row = {"case": case_index, "offset_y_m": offset_y, "mass_factor": mass_factor,
               "friction_factor": friction_factor, "offset_x_m": offset, "bilateral_lift": bool(lifted), "stable_release": bool(stable),
               "minimum_contact_distance": worst, "passed": passed, "final": data.xpos[cube].tolist()}
        rows.append(row)
        print(json.dumps(row), flush=True)
    with report.open("x", encoding="utf-8") as handle:
        json.dump({"scope": "local pose/mass/friction perturbations, scripted 50Hz replay; not learned control",
                   "randomized": randomized, "seed": 20261115, "results": rows}, handle, indent=2)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), "--randomized" in sys.argv[3:])
