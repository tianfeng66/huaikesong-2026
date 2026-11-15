# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy"]
# ///
# Run: uv run scripts/probe_verified_grasp.py PROJECT OUTPUT_DIR
"""Measured two-finger closure probe. No cube-robot collision exclusions."""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import numpy as np


def main(project: Path, output: Path) -> None:
    """Close verified opposing fingers around a supported free body."""
    output.mkdir(parents=True, exist_ok=False)
    root = ET.parse(project / "outputs/scene-contact-profile-02.xml").getroot()
    option = root.find("option")
    assert option is not None
    option.set("timestep", "0.001")
    # Nominal task-level servos for heavy planar base and lift, not hardware calibration.
    actuators = root.find("actuator")
    assert actuators is not None
    for actuator in actuators:
        if actuator.get("joint", "").startswith("base_"):
            actuator.set("kp", "2000")
            actuator.set("kv", "900")
        if actuator.get("joint") == "lift_carriage_joint":
            actuator.set("kp", "8000")
            actuator.set("kv", "1600")
    world = root.find("worldbody")
    assert world is not None
    # Jaw tips extend toward +Y; q2<0 opens the jaws along world Z.
    # Side rails support the block on both sides of its centre of mass;
    # the middle slot leaves clearance for the lower finger.
    table = ET.SubElement(world, "body", name="probe_support", pos="0.168 0.98 1.28")
    for sign in (-1, 1):
        ET.SubElement(table, "geom", name=f"probe_support_{sign}", type="box",
                      pos=f"{sign * 0.055} 0 0", size="0.009 0.055 0.04", rgba="0.2 0.4 0.5 1")
    cube = ET.SubElement(world, "body", name="probe_cube", pos="0.168 0.98 1.355")
    ET.SubElement(cube, "freejoint", name="probe_free")
    ET.SubElement(cube, "geom", name="probe_cube_geom", type="box", size="0.065 0.04 0.035",
                  mass="0.04", friction="1 0.005 0.0001", rgba="0.9 0.4 0.1 1",
                  priority="1", solref="0.005 1")
    destination = ET.SubElement(world, "body", name="destination_support", pos="0.468 0.98 1.28")
    for sign in (-1, 1):
        ET.SubElement(destination, "geom", name=f"destination_support_{sign}", type="box",
                      pos=f"{sign * 0.055} 0 0", size="0.009 0.055 0.04", rgba="0.2 0.7 0.3 1")
    # Rebuild key state explicitly after adding the object, then set mimic positions.
    for key in root.findall("keyframe"):
        root.remove(key)
    model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    data = mujoco.MjData(model)
    for jid in range(model.njnt):
        if model.jnt_limited[jid]:
            data.qpos[model.jnt_qposadr[jid]] = np.clip(0, *model.jnt_range[jid])
    data.qpos[model.jnt_qposadr[model.joint("lift_carriage_joint").id]] = 0.1
    for side in ("lg", "rg"):
        data.qpos[model.jnt_qposadr[model.joint(f"{side}_joint2").id]] = -0.85
    for i in range(model.neq):
        a, b = model.eq_obj1id[i], model.eq_obj2id[i]
        x = data.qpos[model.jnt_qposadr[b]]
        data.qpos[model.jnt_qposadr[a]] = np.polynomial.polynomial.polyval(x, model.eq_data[i, :5])
    for aid in range(model.nu):
        data.ctrl[aid] = data.qpos[model.jnt_qposadr[model.actuator_trnid[aid, 0]]]
    mujoco.mj_forward(model, data)
    cube_id = model.body("probe_cube").id
    sides = {model.body("lg_link3").id, model.body("lg_link6").id}
    keys = ET.SubElement(root, "keyframe")
    ET.SubElement(keys, "key", name="open", qpos=" ".join(map(str, data.qpos)), ctrl=" ".join(map(str, data.ctrl)))
    ET.indent(root)
    (output / "scene.xml").write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
    initial = data.xpos[cube_id].copy()
    worst = 0.0
    rows = []
    release_samples = []
    max_lift = 0.0
    maximum_bilateral_lift = 0.0
    target_xy = np.array([0.468, 0.98])
    grip = model.actuator("lg_joint2").id
    lift = model.actuator("lift_carriage_joint").id
    translate = model.actuator("base_x").id
    # Task-level base translation remains idealized; object contacts remain physical.
    retreat = model.actuator("base_y").id
    recorded_states = []
    recorded_velocities = []
    recorded_actions = []
    recorded_times = []
    for step in range(18000):
        if step >= 500:
            data.ctrl[grip] = min(0.0, -0.85 + (step - 500) * 0.0006)
        if step >= 3000:
            data.ctrl[lift] = max(0.02, 0.1 - (step - 3000) * 0.00004)
        if step >= 6000:
            data.ctrl[translate] = min(0.3, (step - 6000) * 0.00012)
        if step >= 9000:
            data.ctrl[lift] = min(0.1, 0.02 + (step - 9000) * 0.00004)
        if step >= 12000:
            data.ctrl[grip] = max(-0.85, -(step - 12000) * 0.0006)
        if step >= 14000:
            data.ctrl[retreat] = max(-0.15, -(step - 14000) * 0.000075)
        if step % 20 == 0:
            recorded_states.append(data.qpos.copy())
            recorded_velocities.append(data.qvel.copy())
            recorded_actions.append(data.ctrl.copy())
            recorded_times.append(float(data.time))
        mujoco.mj_step(model, data)
        mujoco.mj_forward(model, data)
        worst = min(worst, min((float(c.dist) for c in data.contact), default=0))
        max_lift = max(max_lift, float(data.xpos[cube_id, 2] - initial[2]))
        if step >= 16000:
            other_bodies = set()
            for contact in data.contact:
                pair = {int(model.geom_bodyid[contact.geom1]), int(model.geom_bodyid[contact.geom2])}
                if cube_id in pair:
                    other_bodies.update(pair - {cube_id})
            release_samples.append({
                "supported": model.body("destination_support").id in other_bodies,
                "robot_contact": any(model.body(i).name not in ("world", "probe_support", "destination_support") for i in other_bodies),
                "position_error": float(np.linalg.norm(data.xpos[cube_id, :2] - target_xy)),
                "speed": float(np.linalg.norm(data.qvel[model.jnt_dofadr[model.joint('probe_free').id]:][:3])),
            })
        if step % 100 == 0:
            touched = set()
            for c in data.contact:
                pair = {int(model.geom_bodyid[c.geom1]), int(model.geom_bodyid[c.geom2])}
                if cube_id in pair:
                    touched.update(pair & sides)
            if len(touched) == 2:
                maximum_bilateral_lift = max(maximum_bilateral_lift, float(data.xpos[cube_id, 2] - initial[2]))
            rows.append({"time": float(data.time), "cube": data.xpos[cube_id].tolist(),
                         "jaw_angle": float(data.qpos[model.jnt_qposadr[model.joint('lg_joint2').id]]),
                         "bilateral_contact": len(touched) == 2})
    checks = {
        "bilateral_lift_50mm": maximum_bilateral_lift >= 0.05,
        "transferred_250mm": float(data.xpos[cube_id, 0] - initial[0]) >= 0.25,
        "supported_after_release": bool(release_samples) and all(s["supported"] for s in release_samples),
        "released_from_robot": bool(release_samples) and all(not s["robot_contact"] for s in release_samples),
        "target_20mm": all(s["position_error"] < 0.02 for s in release_samples),
        "settled_speed_10mm_s": all(s["speed"] < 0.01 for s in release_samples),
        "penetration_under_2mm": worst >= -0.002,
        "solver_clean": not bool(np.any(data.warning.number)),
    }
    result = {"checks": checks, "maximum_bilateral_lift_m": maximum_bilateral_lift,
              "release_validation_seconds": len(release_samples) * model.opt.timestep,
              "initial": initial.tolist(), "final": data.xpos[cube_id].tolist(),
              "worst_distance_m": worst, "warnings": data.warning.number.tolist(),
              "bilateral_samples": sum(r["bilateral_contact"] for r in rows),
              "task_success": all(checks.values()),
              "scope": "scripted slotted-fixture transfer using idealized planar base; not calibrated TA2",
              "samples": rows}
    np.savez_compressed(output / "trajectory.npz", qpos=np.asarray(recorded_states),
                        qvel=np.asarray(recorded_velocities), action=np.asarray(recorded_actions),
                        timestamp=np.asarray(recorded_times))
    (output / "closure.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "samples"}, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
