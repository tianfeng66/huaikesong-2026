# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "typer"]
# ///
# Run: uv run scripts/validate_physics.py outputs/scene-v2.xml outputs/physics-audit.json
"""Fail-closed physics qualification. Numerical stability alone is insufficient."""
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import numpy as np
import typer


def main(scene: Path, report: Path, seconds: float = 30.0) -> None:
    """Inspect contact penetration, state drift and solver warnings."""
    if not 0 < seconds <= 300:
        raise typer.BadParameter("seconds must be in (0, 300]")
    model = mujoco.MjModel.from_xml_path(str(scene.resolve()))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    initial = data.qpos.copy()
    penetration_limit = 0.002
    samples = []
    contacts_pass = True
    finite_pass = True
    worst_distance = 0.0
    worst_pair: dict[str, object] | None = None
    for step in range(int(seconds / model.opt.timestep) + 1):
        mujoco.mj_forward(model, data)
        distance = min((float(c.dist) for c in data.contact), default=0.0)
        if distance < worst_distance:
            worst_distance = distance
            worst_contact = min(data.contact, key=lambda contact: float(contact.dist), default=None)
            if worst_contact is not None:
                worst_pair = {"time": float(data.time),
                              "body1": model.body(int(model.geom_bodyid[worst_contact.geom1])).name,
                              "body2": model.body(int(model.geom_bodyid[worst_contact.geom2])).name,
                              "distance_m": float(worst_contact.dist)}
        contacts_pass &= distance >= -penetration_limit
        finite_pass &= bool(np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all())
        if step % 50 == 0:
            pairs = [{"body1": model.body(int(model.geom_bodyid[c.geom1])).name,
                      "body2": model.body(int(model.geom_bodyid[c.geom2])).name,
                      "distance_m": float(c.dist)}
                     for c in data.contact if c.dist < -penetration_limit]
            samples.append({"time": float(data.time), "contacts": data.ncon,
                            "penetrations": pairs,
                            "finite": bool(np.isfinite(data.qpos).all()),
                            "max_speed": float(np.max(np.abs(data.qvel))),
                            "max_coordinate_drift": float(np.max(np.abs(data.qpos - initial)))})
        mujoco.mj_step(model, data)
    warnings_pass = bool(np.all(data.warning.number == 0))
    source = ET.parse(scene).getroot()
    asset_hashes = {}
    for node in source.findall(".//*[@file]"):
        path = (scene.resolve().parent / node.attrib["file"]).resolve()
        asset_hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    result = {"model_sha256": hashlib.sha256(scene.read_bytes()).hexdigest(),
              "asset_sha256": asset_hashes,
              "minimum_contact_distance_all_steps_m": worst_distance,
              "worst_contact_pair": worst_pair,
              "mujoco_version": mujoco.__version__, "penetration_limit_m": penetration_limit,
              "checks": {"contact_penetration": not contacts_pass,
                         "contact_penetration_free": contacts_pass,
                         "finite_state": finite_pass,
                         "solver_warnings": warnings_pass},
              "physics_smoke_passed": contacts_pass and finite_pass and warnings_pass,
              "training_qualified": False, "real_robot_validated": False,
              "qualification_note": "This audit is necessary, not sufficient for training or sim-to-real.",
              "samples": samples}
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print(json.dumps(result["checks"]))
    print(f"Evidence: {report}; training qualification remains pending")
    if not result["physics_smoke_passed"]:
        raise typer.Exit(1)


if __name__ == "__main__":
    typer.run(main)
