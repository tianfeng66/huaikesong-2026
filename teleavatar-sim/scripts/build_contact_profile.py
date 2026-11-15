# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy"]
# ///
# Run: uv run scripts/build_contact_profile.py PROJECT OUTPUT_XML
"""Build a contact profile with only known internal linkage exclusions.

This does not disable global contact, delete collision geometry, or claim that
external grasp contact is validated. Internal exclusions are a model decision
requiring later CAD review and opening-motion tests.
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco

EXCLUSIONS = (
    ("lg_base_link", "lg_link1"), ("lg_base_link", "lg_link2"),
    ("lg_base_link", "lg_link9"), ("lg_base_link", "lg_link10"),
    ("lg_link1", "lg_link9"), ("lg_link1", "lg_link10"),
    ("lg_link2", "lg_link4"), ("lg_link3", "lg_link4"),
    ("lg_link5", "lg_link7"), ("lg_link6", "lg_link7"),
    ("lg_link3", "lg_link6"),
    ("rg_base_link", "rg_link1"), ("rg_base_link", "rg_link2"),
    ("rg_base_link", "rg_link9"), ("rg_base_link", "rg_link10"),
    ("rg_link1", "rg_link9"), ("rg_link1", "rg_link10"),
    ("rg_link2", "rg_link4"), ("rg_link3", "rg_link4"),
    ("rg_link5", "rg_link7"), ("rg_link6", "rg_link7"),
    ("rg_link3", "rg_link6"),
)


def main(project: Path, output: Path) -> None:
    """Create an explicit collision-profile candidate from the precise mesh scene."""
    root = ET.parse(project / "outputs/scene-base-precise-01.xml").getroot()
    contact = root.find("contact")
    if contact is None:
        contact = ET.SubElement(root, "contact")
    existing = {(n.get("body1"), n.get("body2")) for n in contact.findall("exclude")}
    for body1, body2 in EXCLUSIONS:
        if (body1, body2) not in existing and (body2, body1) not in existing:
            ET.SubElement(contact, "exclude", body1=body1, body2=body2)
    world = root.find("worldbody")
    assert world is not None
    for body in world.findall(".//body"):
        body.set("gravcomp", "1")
    ET.indent(root)
    with output.open("x", encoding="utf-8") as handle:
        handle.write(ET.tostring(root, encoding="unicode"))
    model = mujoco.MjModel.from_xml_path(str(output))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    print(f"Contact profile candidate: {model.ngeom} geoms, {data.ncon} contacts,")
    print(f"minimum initial distance: {min((c.dist for c in data.contact), default=0)}")
    print("External contact remains enabled; grasp qualification is pending.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
