"""Local-only absolute-joint command executor; not a robot hardware driver."""
from collections.abc import Callable

import mujoco
import numpy as np
from numpy.typing import NDArray


class InvalidChunk(ValueError):
    """Command chunks must be finite, dimensionally correct and within limits."""


class SimulationFailure(RuntimeError):
    """A physics fault stopped the command sequence; earlier steps are not undone."""


class ChunkExecutor:
    """Own timing checks while deliberately mutating supplied simulation state."""

    def __init__(self, model: mujoco.MjModel, data: mujoco.MjData) -> None:
        self.model = model
        self.data = data
        self.substeps = round(0.02 / model.opt.timestep)
        if self.substeps < 1 or not np.isclose(self.substeps * model.opt.timestep, 0.02):
            raise InvalidChunk("Physics timestep must divide 20 ms")
        mujoco.mj_forward(model, data)
        self._check_physics()

    def _check_physics(self) -> None:
        """Reject disabled constraints and invalid current simulator state."""
        if (int(self.model.opt.disableflags) != 0
                or not np.isfinite(self.data.qpos).all()
                or not np.isfinite(self.data.qvel).all()
                or np.any(self.data.warning.number)
                or any(c.dist < -0.002 for c in self.data.contact)):
            raise SimulationFailure(f"Unsafe physics at time {self.data.time}")

    def execute(self, commands: NDArray[np.floating], *, after_step: Callable[[], None] | None = None) -> None:
        """Validate the entire chunk before executing five 50 Hz setpoints."""
        if commands.shape != (5, self.model.nu) or not np.isfinite(commands).all():
            raise InvalidChunk("Expected five finite actuator command rows")
        limits = self.model.actuator_ctrlrange
        limited = self.model.actuator_ctrllimited.astype(bool)
        if (np.any(commands[:, limited] < limits[limited, 0])
                or np.any(commands[:, limited] > limits[limited, 1])):
            raise InvalidChunk("Command exceeds actuator control range")
        mujoco.mj_forward(self.model, self.data)
        self._check_physics()
        for command in commands:
            self.data.ctrl[:] = command
            for _ in range(self.substeps):
                mujoco.mj_step(self.model, self.data)
                mujoco.mj_forward(self.model, self.data)
                self._check_physics()
                if after_step is not None:
                    after_step()
