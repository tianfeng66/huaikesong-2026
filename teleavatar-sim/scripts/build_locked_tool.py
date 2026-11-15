# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy"]
# ///
# Run: uv run scripts/build_locked_tool.py PROJECT OUTPUT_XML
"""Explicit fixed-gripper reach profile. This model CANNOT grasp objects.

Rigid subassemblies retain collision geometry against other bodies. Internal
contacts inside a welded subassembly are not physical degrees of freedom.
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import numpy as np


def main(project: Path, output: Path) -> None:
    """Build a separate, named model without modifying the articulated baseline."""
    root = ET.parse(project / "outputs/scene-compound-candidate.xml").getroot()
    root.set("model", "TA2_FIXED_TOOL_REACH_NOT_GRASP")
    for section in ("equality", "keyframe"):
        for node in root.findall(section):
            root.remove(node)
    for body in root.findall(".//body"):
        for joint in list(body.findall("joint")):
            if joint.attrib["name"].startswith(("lg_", "rg_")):
                body.remove(joint)
    actuator = root.find("actuator")
    assert actuator is not None
    for node in list(actuator):
        if node.attrib["joint"].startswith(("lg_", "rg_")):
            actuator.remove(node)
    model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    data = mujoco.MjData(model)
    for index in range(model.njnt):
        if model.jnt_limited[index]:
            data.qpos[model.jnt_qposadr[index]] = np.clip(0.0, *model.jnt_range[index])
    data.ctrl[:] = [data.qpos[model.jnt_qposadr[index]] for index in model.actuator_trnid[:, 0]]
    keys = ET.SubElement(root, "keyframe")
    ET.SubElement(keys, "key", name="home", qpos=" ".join(map(str, data.qpos)),
                  ctrl=" ".join(map(str, data.ctrl)))
    ET.indent(root)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as handle:
        handle.write(ET.tostring(root, encoding="unicode"))
    print(f"Fixed-tool reach only: {model.nu} actuators. Grasping unsupported. {output}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
