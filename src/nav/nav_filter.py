"""Small EKF for the TA2 fixed-heading waypoint map.

Wheel odometry provides prediction. Parking on a surveyed waypoint provides an
absolute correction. Without an absolute observation the filter represents
uncertainty, but cannot remove systematic wheel slip or long-term drift.
"""

from __future__ import annotations

import math

import numpy as np


def wrap_angle(value: float) -> float:
    return math.atan2(math.sin(value), math.cos(value))


def encoder_discontinuity(body_delta: np.ndarray, dt: float) -> bool:
    """Reject reconnect/reset jumps that cannot be one physical sample."""
    body_delta = np.asarray(body_delta, dtype=float)
    if body_delta.shape != (3,) or not np.all(np.isfinite(body_delta)):
        return True
    if not math.isfinite(dt) or dt <= 0 or dt > 0.5:
        return True
    return math.hypot(*body_delta[:2]) > 0.03 or abs(body_delta[2]) > 0.12


class PoseEKF:
    """State [map-right, map-forward, heading] with a 3x3 covariance."""

    def __init__(self, pose, covariance=None):
        self.x = np.asarray(pose, dtype=float).copy()
        if self.x.shape != (3,) or not np.all(np.isfinite(self.x)):
            raise ValueError("pose must contain three finite values")
        self.x[2] = wrap_angle(float(self.x[2]))
        self.P = (
            np.diag([0.02**2, 0.02**2, math.radians(3.0) ** 2])
            if covariance is None
            else np.asarray(covariance, dtype=float).reshape(3, 3).copy()
        )

    def predict(self, body_delta) -> np.ndarray:
        """Integrate body [right, forward, yaw] and grow motion uncertainty."""
        dr, df, dyaw = np.asarray(body_delta, dtype=float)
        mid = self.x[2] + dyaw / 2.0
        c, s = math.cos(mid), math.sin(mid)
        world_delta = np.array([c * dr - s * df, s * dr + c * df, dyaw])

        transition = np.eye(3)
        transition[0, 2] = -s * dr - c * df
        transition[1, 2] = c * dr - s * df
        distance = math.hypot(dr, df)
        position_std = 0.0005 + 0.04 * distance
        heading_std = math.radians(0.03) + 0.04 * abs(dyaw) + 0.01 * distance
        process_noise = np.diag([position_std**2, position_std**2, heading_std**2])

        self.x += world_delta
        self.x[2] = wrap_angle(float(self.x[2]))
        self.P = transition @ self.P @ transition.T + process_noise
        self.P = (self.P + self.P.T) / 2.0
        return self.x.copy()

    def update_waypoint(
        self,
        right_m: float,
        forward_m: float,
        heading_rad: float = 0.0,
        position_std_m: float = 0.05,
        heading_std_rad: float = math.radians(3.0),
    ) -> np.ndarray:
        """Fuse a surveyed floor mark. Heading is observed while parked facing the wall."""
        observation = np.array([right_m, forward_m, heading_rad], dtype=float)
        residual = observation - self.x
        residual[2] = wrap_angle(float(residual[2]))
        observation_noise = np.diag(
            [max(position_std_m, 0.01) ** 2] * 2
            + [max(heading_std_rad, math.radians(0.5)) ** 2]
        )
        innovation = self.P + observation_noise
        gain = np.linalg.solve(innovation.T, self.P.T).T
        self.x += gain @ residual
        self.x[2] = wrap_angle(float(self.x[2]))
        identity_minus_gain = np.eye(3) - gain
        self.P = (
            identity_minus_gain @ self.P @ identity_minus_gain.T
            + gain @ observation_noise @ gain.T
        )
        self.P = (self.P + self.P.T) / 2.0
        return self.x.copy()

    def reset(self, pose, position_std_m=0.01, heading_std_rad=math.radians(1.0)):
        self.x = np.asarray(pose, dtype=float).copy()
        self.x[2] = wrap_angle(float(self.x[2]))
        self.P = np.diag([position_std_m**2] * 2 + [heading_std_rad**2])

    def covariance_flat(self) -> list[float]:
        return self.P.reshape(-1).tolist()
