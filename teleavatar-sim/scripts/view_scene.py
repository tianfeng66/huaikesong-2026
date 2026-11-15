# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco", "numpy"]
# ///
# Run: uv run scripts/view_scene.py outputs/scene.xml
"""Open the local MuJoCo viewer with its native joint-control panel."""
import sys
import time
from pathlib import Path

import mujoco
import mujoco.viewer


def main(scene: Path) -> None:
    """Run an isolated simulator; no network or real robot interfaces exist."""
    model = mujoco.MjModel.from_xml_path(str(scene.resolve()))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    with mujoco.viewer.launch_passive(model, data) as viewer:
        viewer.cam.lookat[:] = [0, 0, 0.85]
        viewer.cam.distance = 3.2
        viewer.cam.azimuth = 30
        viewer.cam.elevation = -15
        viewer.opt.geomgroup[3] = 0
        while viewer.is_running():
            started = time.perf_counter()
            mujoco.mj_step(model, data, nstep=8)
            viewer.sync()
            remaining = 8 * model.opt.timestep - (time.perf_counter() - started)
            if remaining > 0:
                time.sleep(remaining)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
