# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "typer"]
# ///
# Run: uv run scripts/build_auto_grasp_probe.py PROJECT OUTPUT_XML
"""Derive a suspended cube pose from the loaded model's fingertip geometry."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import numpy as np
import typer


def main(project: Path, output: Path) -> None:
    """Place cube midway between two measured fingertip bodies, with no support."""
    source = project / "outputs/scene-contact-profile-02.xml"
    model = mujoco.MjModel.from_xml_path(str(source))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    tips = np.array([data.xpos[model.body(name).id] for name in ("lg_link9", "lg_link10")])
    center = tips.mean(axis=0)
    center[2] = data.xpos[model.body("lg_link8").id, 2]
    root = ET.parse(source).getroot()
    world = root.find("worldbody")
    contact = root.find("contact")
    assert world is not None and contact is not None
    ET.SubElement(world, "geom", name="drop_floor", type="plane", pos="0 0 -0.2", size="5 5 0.1")
    cube = ET.SubElement(world, "body", name="task_cube", pos=" ".join(f"{x:.9f}" for x in center))
    ET.SubElement(cube, "freejoint", name="task_cube_free")
    ET.SubElement(cube, "geom", name="task_cube_collision", type="box", size="0.006 0.006 0.006",
                  mass="0.02", friction="1.2 0.03 0.01", solref="0.005 1", solimp="0.95 0.99 0.001")
    ET.SubElement(cube, "site", name="task_cube_center", size="0.001")
    ET.SubElement(contact, "exclude", body1="lg_base_link", body2="task_cube")
    sensor = root.find("sensor") or ET.SubElement(root, "sensor")
    ET.SubElement(sensor, "touch", name="cube_touch", site="task_cube_center")
    ET.indent(root)
    with output.open("x", encoding="utf-8") as handle:
        handle.write(ET.tostring(root, encoding="unicode"))
    print(f"Derived cube center {center.tolist()} from lg_link9/lg_link10")
    print(f"Probe written: {output}")


if __name__ == "__main__":
    typer.run(main)
