# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco", "numpy"]
# ///
# Run: uv run scripts/build_scene.py PROJECT OUTPUT_XML
"""Build a local-only TA2 control testbed from the imported official geometry.

Collision hulls and controller gains are approximations, not calibrated hardware.
The planar base is an idealized slide model, not omni-wheel contact dynamics.
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import numpy as np


def build(project: Path, destination: Path) -> None:
    """Add explicit controllers, mimic constraints and a diagnostic scene."""
    root = ET.parse(project / "outputs/full-import.xml").getroot()
    ET.SubElement(root, "option", timestep="0.002", integrator="implicitfast")
    visual = ET.SubElement(root, "visual")
    ET.SubElement(visual, "global", offwidth="1280", offheight="960")
    ET.SubElement(visual, "headlight", ambient="0.5 0.5 0.5")
    world = root.find("worldbody")
    assert world is not None
    base = world.find("body")
    assert base is not None
    base.set("pos", "0 0 0.14")
    for axis, direction in (("x", "1 0 0"), ("y", "0 1 0")):
        ET.SubElement(base, "joint", name=f"base_{axis}", type="slide", axis=direction,
                      range="-2 2", damping="100", armature="1")
    ET.SubElement(base, "joint", name="base_yaw", type="hinge", axis="0 0 1",
                  range="-3.14159 3.14159", damping="100", armature="1")
    asset = root.find("asset")
    assert asset is not None
    textured: set[str] = set()
    for mesh in asset.findall("mesh"):
        path = Path(mesh.attrib["file"])
        if path.parent.name == "visual":
            colors = sorted(path.parent.glob(f"{path.stem}_*_color.png"))
            if colors:
                name = mesh.attrib["name"]
                ET.SubElement(asset, "texture", name=f"tex_{name}", type="2d", file=str(colors[0]))
                ET.SubElement(asset, "material", name=f"mat_{name}", texture=f"tex_{name}",
                              rgba="1 1 1 1", specular="0.2", shininess="0.25")
                textured.add(name)
    for geom in root.findall(".//geom"):
        if geom.get("contype") == "0":
            name = geom.get("mesh", "")
            geom.set("rgba", "1 1 1 1")
            if name in textured:
                geom.set("material", f"mat_{name}")
        else:
            geom.set("group", "3")
    # Provisional mount transforms; replace with measured camera calibration.
    for body_name, camera in (("eye_Link", "head_rgb"), ("lg_base_link", "left_wrist_rgb"),
                              ("rg_base_link", "right_wrist_rgb")):
        mount = world.find(f".//body[@name='{body_name}']")
        assert mount is not None
        ET.SubElement(mount, "camera", name=camera, pos="0 0 0.06", fovy="65",
                      xyaxes="1 0 0 0 1 0")
    ET.SubElement(world, "geom", name="floor", type="plane", size="5 5 0.1",
                  rgba="0.22 0.26 0.3 1")
    ET.SubElement(world, "light", pos="2 -2 4", dir="-0.4 0.4 -1")
    for name, pos in (("front", "3 0 1.8"), ("side", "0 -3 1.8"), ("rear", "-3 0 1.8")):
        ET.SubElement(world, "camera", name=name, pos=pos, mode="targetbody", target="body_link")
    # Regenerate the imported mimic constraints once from their source.
    for existing in root.findall("equality"):
        root.remove(existing)
    source = ET.parse(project / "assets/incoming/urdf-20261114/teleavatar.urdf").getroot()
    equality = ET.SubElement(root, "equality")
    followers: set[str] = set()
    for joint in source.findall("joint"):
        mimic = joint.find("mimic")
        if mimic is not None:
            name = joint.attrib["name"]
            followers.add(name)
            ET.SubElement(equality, "joint", joint1=name, joint2=mimic.attrib["joint"],
                          polycoef=f"{mimic.get('offset', '0')} {mimic.get('multiplier', '1')} 0 0 0")
    actuator = ET.SubElement(root, "actuator")
    for joint in world.findall(".//joint"):
        name = joint.attrib["name"]
        joint.set("damping", "2")
        joint.set("armature", "0.05")
        if name in followers or name.startswith("wheel"):
            continue
        limits = joint.get("range", "-1 1")
        ET.SubElement(actuator, "position", name=name, joint=name, kp="100", kv="20",
                      ctrlrange=limits, forcerange=joint.get("actuatorfrcrange", "-2000 2000"))
    # Nominal gravity compensation makes this a control sandbox, not system ID.
    for body in world.findall(".//body"):
        body.set("gravcomp", "1")
    destination.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root)
    ET.ElementTree(root).write(destination, encoding="unicode")
    model = mujoco.MjModel.from_xml_path(str(destination))
    data = mujoco.MjData(model)
    for jid in range(model.njnt):
        if model.jnt_limited[jid]:
            data.qpos[model.jnt_qposadr[jid]] = np.clip(0.0, *model.jnt_range[jid])
    ctrl = [float(data.qpos[model.jnt_qposadr[int(jid)]]) for jid in model.actuator_trnid[:, 0]]
    keyframe = ET.SubElement(root, "keyframe")
    ET.SubElement(keyframe, "key", name="home", qpos=" ".join(map(str, data.qpos)),
                  ctrl=" ".join(map(str, ctrl)))
    ET.indent(root)
    ET.ElementTree(root).write(destination, encoding="unicode")
    print(f"Built {destination}: {model.nq} coordinates, {model.nu} controls, {model.neq} couplings")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
