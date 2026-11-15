"""CPU reach environment must not silently use unqualified robot physics."""
from pathlib import Path
import runpy

import pytest
import numpy as np
from gymnasium.utils.env_checker import check_env

ROOT = Path(__file__).resolve().parents[1]


def test_environment_refuses_penetrating_scene_when_constructed() -> None:
    # Given: a known failing scene and the public environment module.
    module = ROOT / "src/reach_env.py"
    assert module.exists(), "Reach environment has not been implemented"
    entry = runpy.run_path(str(module))
    # When/Then: construction refuses the model before policy interaction.
    with pytest.raises(RuntimeError, match="penetration"):
        entry["ReachEnv"](ROOT / "outputs/scene-v2.xml")


def test_api_is_seeded_when_using_explicit_synthetic_fixture(tmp_path: Path) -> None:
    # Given: a synthetic seven-joint fixture, NOT a qualified TA2 model.
    bodies = "".join(f'<body pos="0 0 0.1"><joint name="armL{i}_joint" range="-1 1" damping="2"/><geom size="0.02" contype="0" conaffinity="0"/>' for i in range(1, 8))
    motors = "".join(f'<position name="armL{i}_joint" joint="armL{i}_joint" kp="20" ctrlrange="-1 1"/>' for i in range(1, 8))
    scene = tmp_path / "fixture.xml"
    scene.write_text('<mujoco><option timestep="0.002" gravity="0 0 0"/><worldbody>' + bodies + '<body name="lg_base_link" pos="0 0 0.1"/>' + '</body>' * 7 + '</worldbody><actuator>' + motors + '</actuator><keyframe><key name="home"/></keyframe></mujoco>')
    entry = runpy.run_path(str(ROOT / "src/reach_env.py"))
    env = entry["ReachEnv"](scene)
    # When: the external Gymnasium checker exercises reset and step.
    check_env(env, skip_render_check=True)
    first, _ = env.reset(seed=91)
    second, _ = env.reset(seed=91)
    # Then: repeated seeds reproduce observations and valid actions advance time.
    assert np.array_equal(first, second)
    for seed in range(10000, 10100):
        _, info = env.reset(seed=seed)
        assert info["distance"] >= 0.03, "Target starts too close to success radius"
    before = env.data.time
    env.step(np.zeros(7, dtype=np.float32))
    assert env.data.time == pytest.approx(before + 0.02)
    env.close()


def test_control_period_is_independent_of_physics_timestep(tmp_path: Path) -> None:
    # Given: the same test mechanism integrated at half the time step.
    test_api_is_seeded_when_using_explicit_synthetic_fixture(tmp_path)
    scene = tmp_path / "fixture.xml"
    scene.write_text(scene.read_text().replace('timestep="0.002"', 'timestep="0.001"'))
    env = runpy.run_path(str(ROOT / "src/reach_env.py"))["ReachEnv"](scene)
    env.reset(seed=91)
    # When: a single control action is executed.
    env.step(np.zeros(7, dtype=np.float32))
    # Then: the public control duration remains twenty milliseconds.
    assert env.data.time == pytest.approx(0.02)
    env.close()


def test_transient_contact_terminates_when_substep_recovers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: real simulator data plus a controlled one-step collision signal.
    test_api_is_seeded_when_using_explicit_synthetic_fixture(tmp_path)
    entry = runpy.run_path(str(ROOT / "src/reach_env.py"))
    env = entry["ReachEnv"](tmp_path / "fixture.xml")
    env.reset(seed=91)
    calls = 0

    def one_bad_step() -> bool:
        nonlocal calls
        calls += 1
        return calls == 1

    assert hasattr(env, "_physics_failed"), "Every physics substep must be checked"
    monkeypatch.setattr(env, "_physics_failed", one_bad_step)
    # When: a collision occurs only on the first substep.
    _, _, terminated, _, info = env.step(np.zeros(7, dtype=np.float32))
    # Then: a subsequent recovery must not conceal the unsafe contact.
    assert terminated
    assert info["collision_failure"]
    assert env.data.time == pytest.approx(0.002)
    env.close()
