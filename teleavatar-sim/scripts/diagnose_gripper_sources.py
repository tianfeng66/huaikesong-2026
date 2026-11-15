# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy"]
# ///
# Run: uv run scripts/diagnose_gripper_sources.py PROJECT
"""Probe independent gripper source angles; no simulator assets are changed."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import numpy as np


def main(project: Path) -> None:
    """Compare initial interpenetration across gripper configurations."""
    model = mujoco.MjModel.from_xml_path(str(project / "outputs/scene-compound-candidate.xml"))
    data = mujoco.MjData(model)
    source = ET.parse(project / "assets/incoming/urdf-20261114/teleavatar.urdf").getroot()
    for first in (0.0, 0.25, 0.5, 0.75, 1.0):
        for second in (0.0, -0.25, -0.5, -0.75, -0.98):
            mujoco.mj_resetDataKeyframe(model, data, 0)
            for prefix in ("lg", "rg"):
                data.qpos[model.jnt_qposadr[model.joint(f"{prefix}_joint1").id]] = first
                data.qpos[model.jnt_qposadr[model.joint(f"{prefix}_joint2").id]] = second
            for node in source.findall("joint"):
                mimic = node.find("mimic")
                if mimic is not None:
                    joint = model.joint(node.attrib["name"]).id
                    master = model.joint(mimic.attrib["joint"]).id
                    data.qpos[model.jnt_qposadr[joint]] = (
                        float(mimic.get("multiplier", "1")) * data.qpos[model.jnt_qposadr[master]]
                        + float(mimic.get("offset", "0")))
            mujoco.mj_forward(model, data)
            minimum = min((float(c.dist) for c in data.contact), default=0)
            print(first, second, "min_dist", round(minimum, 6), "contacts", data.ncon,
                  "eq_error", float(np.max(np.abs(data.efc_pos[:model.neq]))))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
