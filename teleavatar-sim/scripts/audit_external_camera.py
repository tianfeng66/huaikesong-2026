# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "pillow"]
# ///
# Run: uv run scripts/audit_external_camera.py EPISODE OUTPUT
"""Measure visibility of an explicitly external, fixed simulation camera."""
import json
import sys
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image


def main(episode: Path, output: Path) -> None:
    """Render task milestones with segmentation-based object visibility."""
    output.mkdir(parents=True, exist_ok=False)
    model = mujoco.MjModel.from_xml_path(str(episode / "scene.xml"))
    data = mujoco.MjData(model)
    camera = mujoco.MjvCamera()
    camera.lookat[:] = [0.32, 0.98, 1.38]
    camera.distance = 0.85
    camera.azimuth = 90
    camera.elevation = -25
    options = mujoco.MjvOption()
    options.geomgroup[3] = 0
    cube_geom = model.geom("probe_cube_geom").id
    rows = []
    with np.load(episode / "trajectory.npz", allow_pickle=False) as recording:
        with mujoco.Renderer(model, height=360, width=480) as renderer:
            for index in (0, 100, 250, 400, 550, 700, 850):
                data.qpos[:] = recording["qpos"][index]
                data.qvel[:] = recording["qvel"][index]
                data.time = float(recording["timestamp"][index])
                mujoco.mj_forward(model, data)
                renderer.update_scene(data, camera=camera, scene_option=options)
                Image.fromarray(renderer.render()).save(output / f"frame-{index:04d}.png")
                renderer.enable_segmentation_rendering()
                segmentation = renderer.render()
                pixels = int(np.count_nonzero((segmentation[:, :, 0] == cube_geom)
                                              & (segmentation[:, :, 1] == int(mujoco.mjtObj.mjOBJ_GEOM))))
                renderer.disable_segmentation_rendering()
                rows.append({"index": index, "time": data.time, "cube_pixels": pixels})
    result = {"camera_type": "external_fixed_simulation_camera_not_robot_camera",
              "lookat": camera.lookat.tolist(), "distance": camera.distance,
              "azimuth": camera.azimuth, "elevation": camera.elevation,
              "milestone_visibility_passed": all(row["cube_pixels"] >= 100 for row in rows),
              "samples": rows}
    (output / "visibility.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
