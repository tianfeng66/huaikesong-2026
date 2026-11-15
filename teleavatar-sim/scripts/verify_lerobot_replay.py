# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["lerobot==0.4.4", "mujoco==4.0.1", "numpy"]
# ///
# Run: uv run --python 3.11 scripts/verify_lerobot_replay.py PROJECT REPORT
"""Validate full task outcomes through the upstream dataset and chunk executor."""
import json
import runpy
import sys
from pathlib import Path

import mujoco
import numpy as np
from lerobot.datasets.lerobot_dataset import LeRobotDataset


def main(project: Path, report: Path) -> None:
    """Measure lift, transport, release and settling at each physics step."""
    dataset = LeRobotDataset(repo_id="local/ta2-fixture-diagnostic", root=project / "outputs/lerobot-refined-01")
    model = mujoco.MjModel.from_xml_path(str(project / "outputs/transfer-contact-refined-01/scene.xml"))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    runner_type = runpy.run_path(str(project / "src/chunk_executor.py"))["ChunkExecutor"]
    runner = runner_type(model, data)
    cube = model.body("probe_cube").id
    support = model.body("destination_support").id
    fingers = {model.body("lg_link3").id, model.body("lg_link6").id}
    vadr = model.jnt_dofadr[model.joint("probe_free").id]
    initial = data.xpos[cube].copy()
    lifted = False
    stable = True
    samples = 0
    worst = 0.0

    def observe() -> None:
        """Read-only task monitor for every completed integrator step."""
        nonlocal lifted, stable, samples, worst
        touched = set()
        for contact in data.contact:
            worst = min(worst, float(contact.dist))
            pair = {int(model.geom_bodyid[contact.geom1]), int(model.geom_bodyid[contact.geom2])}
            if cube in pair:
                touched.update(pair - {cube})
        lifted |= fingers.issubset(touched) and data.xpos[cube, 2] - initial[2] > 0.05
        if data.time >= 16:
            samples += 1
            stable &= (touched == {support}
                       and np.linalg.norm(data.xpos[cube, :2] - [0.468, 0.98]) < 0.02
                       and np.linalg.norm(data.qvel[vadr:vadr + 3]) < 0.01)

    for index in range(len(dataset)):
        command = dataset[index]["command_chunk"].numpy().astype(np.float64)
        runner.execute(command, after_step=observe)
    checks = {"bilateral_lift": bool(lifted), "stable_released_on_target": bool(stable),
              "release_window": samples >= 1999,
              "transport": float(data.xpos[cube, 0] - initial[0]) >= 0.25}
    result = {"checks": checks, "task_success": all(checks.values()), "minimum_distance": worst,
              "final_cube": data.xpos[cube].tolist(), "time": float(data.time),
              "scope": "upstream LeRobot replay; scripted expert; idealized base; uncalibrated"}
    with report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print(json.dumps(result, indent=2))
    if not result["task_success"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
