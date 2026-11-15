# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "typer"]
# ///
# Run: uv run scripts/build_suspended_grasp.py PROJECT OUTPUT_XML
"""Build a free-space two-finger grasp probe from the qualified contact profile."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import typer


def main(project: Path, output: Path) -> None:
    """Place a free cube between the modeled fingers without a weld."""
    root = ET.parse(project / "outputs/scene-contact-profile-02.xml").getroot()
    world = root.find("worldbody")
    contact = root.find("contact")
    assert world is not None and contact is not None
    # Keep a distant floor only as a fall-safety boundary, not a support surface.
    ET.SubElement(world, "geom", name="drop_floor", type="plane", pos="0 0 -0.2",
                  size="5 5 0.1", friction="0.8 0.02 0.01")
    cube = ET.SubElement(world, "body", name="task_cube", pos="0.153 0.852 1.454")
    ET.SubElement(cube, "freejoint", name="task_cube_free")
    ET.SubElement(cube, "geom", name="task_cube_collision", type="box", size="0.014 0.014 0.014",
                  mass="0.04", friction="1.2 0.03 0.01", solref="0.005 1",
                  solimp="0.95 0.99 0.001", rgba="0.8 0.2 0.1 1")
    ET.SubElement(cube, "site", name="task_cube_center", size="0.002", rgba="1 0 0 1")
    ET.SubElement(contact, "exclude", body1="lg_base_link", body2="task_cube")
    ET.SubElement(contact, "exclude", body1="rg_base_link", body2="task_cube")
    sensor = root.find("sensor") or ET.SubElement(root, "sensor")
    ET.SubElement(sensor, "touch", name="cube_touch", site="task_cube_center")
    ET.SubElement(sensor, "framepos", name="cube_position", objtype="site", objname="task_cube_center")
    ET.indent(root)
    with output.open("x", encoding="utf-8") as handle:
        handle.write(ET.tostring(root, encoding="unicode"))
    model = mujoco.MjModel.from_xml_path(str(output))
    print(f"Suspended grasp probe: nq={model.nq}; free cube; no support table; no weld")


if __name__ == "__main__":
    typer.run(main)
