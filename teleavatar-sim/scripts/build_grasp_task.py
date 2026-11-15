# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "typer"]
# ///
# Run: uv run scripts/build_grasp_task.py PROJECT OUTPUT_XML
"""Build a staged physical cube task with a support table and target zone."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import typer


def main(project: Path, output: Path) -> None:
    """Add free cube, table, target site and sensors; never weld the cube."""
    root = ET.parse(project / "outputs/scene-contact-profile-02.xml").getroot()
    option = root.find("option")
    assert option is not None
    option.set("timestep", "0.0005")
    option.set("iterations", "100")
    option.set("integrator", "implicitfast")
    world = root.find("worldbody")
    assert world is not None
    table = ET.SubElement(world, "body", name="task_table", pos="0.153 0.82 0.60")
    ET.SubElement(table, "geom", name="task_table_top", type="box", size="0.35 0.35 0.02",
                  contype="1", conaffinity="1", friction="0.8 0.02 0.01", solref="0.005 1", solimp="0.95 0.99 0.001", rgba="0.25 0.3 0.35 1")
    cube = ET.SubElement(world, "body", name="task_cube", pos="0.153 0.82 1.445")
    ET.SubElement(cube, "freejoint", name="task_cube_free")
    ET.SubElement(cube, "geom", name="task_cube_collision", type="box", size="0.018 0.018 0.018",
                  mass="0.08", friction="1.0 0.02 0.01", rgba="0.8 0.2 0.1 1")
    ET.SubElement(cube, "site", name="task_cube_center", size="0.003", rgba="1 0 0 1")
    target = ET.SubElement(world, "site", name="task_target", pos="0.153 0.68 1.445", size="0.025",
                           type="cylinder", rgba="0.1 0.8 0.2 0.45")
    contact = root.find("contact")
    assert contact is not None
    ET.SubElement(contact, "exclude", body1="lg_base_link", body2="task_cube")
    ET.SubElement(contact, "exclude", body1="rg_base_link", body2="task_cube")
    sensors = root.find("sensor")
    if sensors is None:
        sensors = ET.SubElement(root, "sensor")
    ET.SubElement(sensors, "touch", name="cube_touch", site="task_cube_center")
    ET.SubElement(sensors, "framepos", name="cube_position", objtype="site", objname="task_cube_center")
    ET.SubElement(sensors, "framepos", name="target_position", objtype="site", objname="task_target")
    ET.indent(root)
    with output.open("x", encoding="utf-8") as handle:
        handle.write(ET.tostring(root, encoding="unicode"))
    model = mujoco.MjModel.from_xml_path(str(output))
    print(f"Staged grasp task: nq={model.nq}, free cube, support table, target zone")


if __name__ == "__main__":
    typer.run(main)
