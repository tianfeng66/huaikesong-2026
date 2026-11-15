# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "pillow"]
# ///
# Run: uv run scripts/configure_task_cameras.py EPISODE OUTPUT
"""Inspect provisional fixed cameras for the sideways fixture task, not calibration."""
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from PIL import Image


def main(episode: Path, output: Path) -> None:
    """Set static camera poses once; never track object ground truth at runtime."""
    output.mkdir(parents=True, exist_ok=False)
    model = mujoco.MjModel.from_xml_path(str(episode / "scene.xml"))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    root = ET.parse(episode / "scene.xml").getroot()
    # World positions are design choices for this simulated fixture only.
    poses = {"head_rgb": (0.48, 0.05, 1.65),
             "left_wrist_rgb": (0.25, 0.85, 1.52),
             "right_wrist_rgb": (0.24, -0.67, 1.50)}
    aim = np.array([0.32, 0.98, 1.37])
    for name, position in poses.items():
        camera = model.camera(name).id
        body = model.cam_bodyid[camera]
        rotation = data.xmat[body].reshape(3, 3)
        position_array = np.array(position)
        back = position_array - aim
        back /= np.linalg.norm(back)
        right = np.cross([0., 0., 1.], back)
        right /= np.linalg.norm(right)
        up = np.cross(back, right)
        local = rotation.T @ (position_array - data.xpos[body])
        axes = np.concatenate((rotation.T @ right, rotation.T @ up))
        node = root.find(f".//camera[@name='{name}']")
        assert node is not None
        node.set("pos", " ".join(map(str, local)))
        node.set("xyaxes", " ".join(map(str, axes)))
        node.set("fovy", "80")
    target = output / "scene.xml"
    ET.indent(root)
    target.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
    updated = mujoco.MjModel.from_xml_path(str(target))
    state = mujoco.MjData(updated)
    mujoco.mj_resetDataKeyframe(updated, state, 0)
    mujoco.mj_forward(updated, state)
    options = mujoco.MjvOption()
    options.geomgroup[3] = 0
    with mujoco.Renderer(updated, height=224, width=224) as renderer:
        for name in poses:
            renderer.update_scene(state, camera=name, scene_option=options)
            Image.fromarray(renderer.render()).save(output / f"{name}.png")
    print("Fixed simulated task cameras saved; hardware extrinsics remain uncalibrated")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
