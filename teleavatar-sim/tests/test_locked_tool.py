"""Locked-tool reach is a separate model, not an articulated grasp fix."""
from pathlib import Path
import subprocess
import sys

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def test_locked_tool_is_stable_without_disabling_contacts(tmp_path: Path) -> None:
    # Given: an explicit fixed-tool profile builder.
    script = ROOT / "scripts/build_locked_tool.py"
    assert script.exists(), "Profile builder missing"
    scene = tmp_path / "locked.xml"
    # When: the actual profile is built and held for two simulated seconds.
    subprocess.run([sys.executable, "-I", str(script), str(ROOT), str(scene)], check=True)
    model = mujoco.MjModel.from_xml_path(str(scene))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    initial = data.qpos.copy()
    deepest = 0.0
    for _ in range(1000):
        mujoco.mj_step(model, data)
        deepest = min(deepest, min((c.dist for c in data.contact), default=0.0))
    # Then: no contact bypass flags, no moving fingers, negligible drift.
    assert int(model.opt.disableflags) == 0
    assert not any(model.joint(i).name.startswith(("lg_", "rg_")) for i in range(model.njnt))
    assert model.nu == 18
    assert deepest >= -0.002
    assert np.max(np.abs(data.qpos - initial)) < 0.001
    assert model.ngeom > 100
