"""Internal linkage contacts are excluded while external contacts remain enabled."""
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import mujoco

ROOT = Path(__file__).resolve().parents[1]


def test_gripper_internal_linkage_exclusions_preserve_external_physics(tmp_path: Path) -> None:
    # Given: the official geometry and a dedicated contact profile.
    script = ROOT / "scripts/build_contact_profile.py"
    assert script.exists(), "Contact profile builder must exist"
    scene = tmp_path / "profile.xml"
    # When: the profile is built and loaded.
    subprocess.run([sys.executable, "-I", str(script), str(ROOT), str(scene)], check=True)
    root = ET.parse(scene).getroot()
    pairs = {(node.attrib["body1"], node.attrib["body2"])
             for node in root.findall("./contact/exclude")}
    assert ("lg_base_link", "lg_link10") in pairs
    assert ("rg_base_link", "rg_link10") in pairs
    model = mujoco.MjModel.from_xml_path(str(scene))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    assert model.opt.disableflags == 0
    assert all(c.dist >= -0.002 for c in data.contact)
