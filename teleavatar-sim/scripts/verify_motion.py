# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "typer"]
# ///
# Run: uv run scripts/verify_motion.py SCENE REPORT
"""Measure joint tracking, finite state and contact in a local reach envelope."""
import json
from pathlib import Path

import mujoco
import numpy as np
import typer


def main(scene: Path, report: Path) -> None:
    """Audit bounded individual arm motions; not a full-workspace guarantee."""
    model = mujoco.MjModel.from_xml_path(str(scene.resolve()))
    data = mujoco.MjData(model)
    rows = []
    for side in ("L", "R"):
        for index in range(1, 8):
            name = f"arm{side}{index}_joint"
            actuator = model.actuator(name).id
            joint = model.joint(name).id
            adr = model.jnt_qposadr[joint]
            for sign in (-1, 1):
                mujoco.mj_resetDataKeyframe(model, data, 0)
                before = float(data.qpos[adr])
                target = float(np.clip(before + sign * 0.05, *model.actuator_ctrlrange[actuator]))
                data.ctrl[actuator] = target
                worst = 0.0
                finite = True
                for _ in range(500):
                    mujoco.mj_step(model, data)
                    mujoco.mj_forward(model, data)
                    worst = min(worst, min((float(c.dist) for c in data.contact), default=0))
                    finite &= bool(np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all())
                error = abs(float(data.qpos[adr]) - target)
                rows.append({"joint": name, "sign": sign, "initial": before,
                             "target": target, "final": float(data.qpos[adr]),
                             "tracking_error_rad": error, "minimum_contact_distance_m": worst,
                             "finite": finite, "warnings": int(data.warning.number.sum()),
                             "passed": finite and worst >= -0.002 and error < 0.02
                             and not np.any(data.warning.number)})
    passed = all(row["passed"] for row in rows)
    with report.open("x", encoding="utf-8") as handle:
        json.dump({"scope": "individual +/-0.05 rad arm perturbations from home",
                   "passed": passed, "results": rows}, handle, indent=2)
    print(f"Local motion checks: {sum(row['passed'] for row in rows)}/{len(rows)} passed")
    if not passed:
        raise typer.Exit(1)


if __name__ == "__main__":
    typer.run(main)
