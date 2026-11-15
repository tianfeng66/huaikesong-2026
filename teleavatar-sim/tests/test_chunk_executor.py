"""Execute native VLA-style command chunks against real simulation dynamics."""
import runpy
from pathlib import Path

import mujoco
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_chunk_advances_exactly_one_visual_frame() -> None:
    # Given: a real recorded five-command chunk and the matching scene.
    module = ROOT / "src/chunk_executor.py"
    assert module.is_file(), "Action chunk executor missing"
    executor = runpy.run_path(str(module))["ChunkExecutor"]
    episode = ROOT / "outputs/transfer-contact-refined-01"
    model = mujoco.MjModel.from_xml_path(str(episode / "scene.xml"))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    with np.load(episode / "trajectory.npz", allow_pickle=False) as trajectory:
        commands = trajectory["action"][:5].copy()
    runner = executor(model, data)
    # When: the five commands are applied through MuJoCo.
    observed = []
    runner.execute(commands, after_step=lambda: observed.append(float(data.time)))
    assert len(observed) == 100
    assert observed[-1] == pytest.approx(0.1)
    # Then: simulation progresses 100 ms without direct state assignment.
    assert data.time == pytest.approx(0.1)
    assert np.isfinite(data.qpos).all()


def test_invalid_chunk_is_atomic() -> None:
    # Given: a valid first command followed by a NaN command.
    module = ROOT / "src/chunk_executor.py"
    assert module.is_file(), "Action chunk executor missing"
    executor = runpy.run_path(str(module))["ChunkExecutor"]
    model = mujoco.MjModel.from_xml_path(str(ROOT / "outputs/transfer-contact-refined-01/scene.xml"))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    commands = np.tile(data.ctrl, (5, 1))
    commands[3, 0] = np.nan
    before = data.qpos.copy()
    # When/Then: validation happens before any action is applied.
    with pytest.raises(ValueError):
        executor(model, data).execute(commands)
    assert data.time == 0
    assert np.array_equal(before, data.qpos)


@pytest.mark.parametrize("unsafe", ["penetration", "contact_disabled"])
def test_initial_physics_is_checked_before_execution(unsafe: str) -> None:
    # Given: an invalid initial scene or disabled collision processing.
    module = runpy.run_path(str(ROOT / "src/chunk_executor.py"))
    path = ROOT / ("outputs/scene-v2.xml" if unsafe == "penetration"
                   else "outputs/transfer-contact-refined-01/scene.xml")
    model = mujoco.MjModel.from_xml_path(str(path))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    if unsafe == "contact_disabled":
        model.opt.disableflags |= int(mujoco.mjtDisableBit.mjDSBL_CONTACT)
    # When/Then: construction must reject before simulated time advances.
    with pytest.raises(RuntimeError):
        module["ChunkExecutor"](model, data)
    assert data.time == 0
