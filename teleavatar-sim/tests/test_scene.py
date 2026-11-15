"""Integration contracts for the local TA2 model builder."""
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def test_full_scene_builds_and_steps_when_official_assets_exist(tmp_path: Path) -> None:
    # Given: the downloaded official model and a separate output directory.
    script = ROOT / "scripts" / "build_scene.py"
    assert script.is_file(), "The reproducible scene builder must exist"
    target = tmp_path / "scene.xml"
    # When: the public CLI builds the simulation.
    subprocess.run([sys.executable, "-I", str(script), str(ROOT), str(target)], check=True)
    model = mujoco.MjModel.from_xml_path(str(target))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_step(model, data, nstep=500)
    # Then: driven joints, mimic constraints and numerical state are operational.
    assert model.nu == 22  # Also includes idealized planar yaw.
    assert model.neq == 14
    assert np.isfinite(data.qpos).all()
    assert abs(data.time - 1.0) < 1e-8
    assert np.max(np.abs(data.qvel)) < 10
    assert model.ncam == 6
    assert model.ntex >= 39
    for camera in ("head_rgb", "left_wrist_rgb", "right_wrist_rgb"):
        assert model.cam_bodyid[model.camera(camera).id] != 0


def test_scene_retains_collision_geometry_when_visuals_hidden(tmp_path: Path) -> None:
    # Given: a built scene.
    script = ROOT / "scripts" / "build_scene.py"
    assert script.is_file(), "The reproducible scene builder must exist"
    target = tmp_path / "scene.xml"
    # When: the model is exported.
    subprocess.run([sys.executable, "-I", str(script), str(ROOT), str(target)], check=True)
    root = ET.parse(target).getroot()
    # Then: collisions remain enabled independently of rendering visibility.
    collisions = root.findall(".//geom[@group='3']")
    assert len(collisions) >= 41
    assert all(g.get("contype", "1") != "0" for g in collisions)
