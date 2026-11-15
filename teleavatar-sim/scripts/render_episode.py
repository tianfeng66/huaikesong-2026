# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "numpy", "pillow"]
# ///
# Run: uv run scripts/render_episode.py EPISODE OUTPUT
"""Render saved simulation states, preserving observation/action timestamps.

Native NPZ/PNG diagnostic schema, not a claim of LeRobot compatibility.
Robot cameras retain provisional uncalibrated transforms.
"""
import json
import sys
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image


def main(episode: Path, output: Path) -> None:
    """Export fixed external-camera observations and intervening 50 Hz commands."""
    output.mkdir(parents=True, exist_ok=False)
    model = mujoco.MjModel.from_xml_path(str(episode / "scene.xml"))
    data = mujoco.MjData(model)
    cameras = ("external_fixed",)
    external = mujoco.MjvCamera()
    external.lookat[:] = [0.32, 0.98, 1.38]
    external.distance = 0.85
    external.azimuth = 90
    external.elevation = -25
    visibility = []
    cube_geom = model.geom("probe_cube_geom").id
    for camera in cameras:
        (output / camera).mkdir()
    options = mujoco.MjvOption()
    options.geomgroup[3] = 0
    records = []
    with np.load(episode / "trajectory.npz", allow_pickle=False) as trajectory:
        times = trajectory["timestamp"]
        if not np.allclose(np.diff(times), 0.02):
            raise RuntimeError("Trajectory cadence mismatch")
        with mujoco.Renderer(model, height=224, width=224) as renderer:
            for index in range(0, len(times), 5):
                data.qpos[:] = trajectory["qpos"][index]
                data.qvel[:] = trajectory["qvel"][index]
                data.time = float(times[index])
                mujoco.mj_forward(model, data)
                images = {}
                for camera in cameras:
                    renderer.update_scene(data, camera=external, scene_option=options)
                    filename = f"{camera}/{index:06d}.png"
                    Image.fromarray(renderer.render()).save(output / filename)
                    images[camera] = filename
                    renderer.enable_segmentation_rendering()
                    mask = renderer.render()
                    visibility.append(int(np.count_nonzero((mask[:, :, 0] == cube_geom)
                                                           & (mask[:, :, 1] == int(mujoco.mjtObj.mjOBJ_GEOM)))))
                    renderer.disable_segmentation_rendering()
                # Robot-only state; exclude free object's privileged qpos.
                ids = model.actuator_trnid[:, 0]
                state = trajectory["qpos"][index][model.jnt_qposadr[ids]]
                records.append({"timestamp": float(times[index]), "images": images,
                                "state": state.tolist(),
                                "action_chunk": trajectory["action"][index:index + 5].tolist(),
                                "action_timestamps": times[index:index + 5].tolist()})
    task = json.loads((episode / "closure.json").read_text(encoding="utf-8"))
    result = {"schema": "ta2.native.visual-diagnostic.v1", "image_hz": 10,
              "action_hz": 50, "task": "Move the block to the destination rails and release it",
              "episode_success": task["task_success"], "camera_calibrated": False,
              "lerobot_validated": False, "visual_quality_validated": False,
              "object_visibility_all_frames": bool(visibility) and min(visibility) >= 100,
              "minimum_visible_object_pixels": min(visibility),
              "camera_type": "external_fixed_not_robot_camera",
              "camera_pose": {"lookat": external.lookat.tolist(), "distance": external.distance,
                              "azimuth": external.azimuth, "elevation": external.elevation},
              "action_names": [model.actuator(i).name for i in range(model.nu)],
              "action_semantics": "absolute joint targets; radians or meters per joint type",
              "records": records}
    (output / "dataset.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Exported {len(records)} external-camera observations; native schema only", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
