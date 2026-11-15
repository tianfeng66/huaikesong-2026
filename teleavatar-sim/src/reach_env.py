"""CPU MuJoCo reach prototype, blocked until collision geometry is qualified.

Task uses privileged kinematic observations, not a vision/VLA policy interface.
Base and opposite arm are held at their reset targets by existing controllers.
"""
from pathlib import Path
from typing import ClassVar, TypedDict

import gymnasium as gym
import mujoco
import numpy as np
from numpy.typing import NDArray


class ReachInfo(TypedDict):
    """Explicit diagnostic values separate from the policy observation."""

    distance: float
    is_success: bool
    collision_failure: bool


class PhysicsQualificationError(RuntimeError):
    """The simulation contains unacceptable initial interpenetration."""

    def __init__(self, distance: float) -> None:
        self.distance = distance
        super().__init__(f"Initial penetration {distance:.6f} m; fix model before training")


class ReachEnv(gym.Env):
    """Mutable environment owning one simulator state and seeded task generator."""

    metadata: ClassVar[dict[str, list[str]]] = {"render_modes": []}

    def __init__(self, scene: Path) -> None:
        self.model = mujoco.MjModel.from_xml_path(str(scene.resolve()))
        self.data = mujoco.MjData(self.model)
        self.substeps = round(0.02 / self.model.opt.timestep)
        if self.substeps < 1 or not np.isclose(self.substeps * self.model.opt.timestep, 0.02):
            raise RuntimeError("Physics timestep must divide the 20 ms control interval")
        mujoco.mj_resetDataKeyframe(self.model, self.data, 0)
        mujoco.mj_forward(self.model, self.data)
        depth = min((float(c.dist) for c in self.data.contact), default=0.0)
        if depth < -0.002:
            raise PhysicsQualificationError(depth)
        self.arm_joints = np.array([self.model.joint(f"armL{i}_joint").id for i in range(1, 8)])
        self.actuators = np.array([self.model.actuator(f"armL{i}_joint").id for i in range(1, 8)])
        self.qadr = self.model.jnt_qposadr[self.arm_joints]
        self.vadr = self.model.jnt_dofadr[self.arm_joints]
        self.tip = self.model.body("lg_base_link").id
        self.action_space = gym.spaces.Box(-1.0, 1.0, shape=(7,), dtype=np.float32)
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, shape=(24,), dtype=np.float32)
        self.target = np.zeros(3)
        self.steps = 0
        self.finished = True

    def _observation(self) -> NDArray[np.float32]:
        return np.concatenate((self.data.qpos[self.qadr], self.data.qvel[self.vadr],
                               self.data.ctrl[self.actuators], self.target - self.data.xpos[self.tip])).astype(np.float32)

    def reset(self, *, seed: int | None = None,
              options: dict[str, float] | None = None) -> tuple[NDArray[np.float32], ReachInfo]:
        """Sample a local target; reachability will be measured, not presumed."""
        super().reset(seed=seed)
        if options:
            raise NotImplementedError("Custom reset options are not supported")
        mujoco.mj_resetDataKeyframe(self.model, self.data, 0)
        mujoco.mj_forward(self.model, self.data)
        # Reject trivial goals; a stationary policy must not receive success.
        for _ in range(1000):
            offset = self.np_random.uniform(-0.06, 0.06, 3)
            if np.linalg.norm(offset) >= 0.03:
                break
        else:
            raise RuntimeError("Unable to sample a nontrivial target")
        self.target = self.data.xpos[self.tip].copy() + offset
        self.steps = 0
        self.finished = False
        distance = float(np.linalg.norm(self.target - self.data.xpos[self.tip]))
        return self._observation(), {"distance": distance, "is_success": False,
                                     "collision_failure": False}

    def _physics_failed(self) -> bool:
        """Inspect each integrator step so transient failures cannot disappear."""
        finite = np.isfinite(self.data.qpos).all() and np.isfinite(self.data.qvel).all()
        warnings = np.any(self.data.warning.number != 0)
        penetration = any(c.dist < -0.002 for c in self.data.contact)
        return bool(not finite or warnings or penetration)

    def step(self, action: NDArray[np.float32]) -> tuple[NDArray[np.float32], float, bool, bool, ReachInfo]:
        """Apply bounded position increments and physically execute 20 ms."""
        if self.finished:
            raise gym.error.ResetNeeded("Call reset before stepping")
        if not self.action_space.contains(action) or not np.isfinite(action).all():
            raise gym.error.InvalidAction(action)
        before = float(np.linalg.norm(self.target - self.data.xpos[self.tip]))
        proposed = self.data.ctrl[self.actuators] + action * 0.01
        limits = self.model.actuator_ctrlrange[self.actuators]
        self.data.ctrl[self.actuators] = np.clip(proposed, limits[:, 0], limits[:, 1])
        collision = False
        for _ in range(self.substeps):
            mujoco.mj_step(self.model, self.data)
            mujoco.mj_forward(self.model, self.data)
            collision = self._physics_failed()
            if collision:
                break
        self.steps += 1
        distance = float(np.linalg.norm(self.target - self.data.xpos[self.tip]))
        success = distance < 0.015 and not collision
        terminated = success or collision
        truncated = self.steps >= 250 and not terminated
        self.finished = terminated or truncated
        # Dense distance cost supplies a learning signal at every safe step.
        reward = 10 * (before - distance) - distance - 0.0001 * float(np.square(action).sum())
        reward += 1.0 if success else 0.0
        reward -= 100.0 if collision else 0.0
        return self._observation(), reward, terminated, truncated, {
            "distance": distance, "is_success": success, "collision_failure": collision,
        }
