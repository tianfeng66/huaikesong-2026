"""Dependency-free helpers for the TeleAvatar left-arm hold mode."""

from __future__ import annotations

import numpy as np

LEFT_ARM_HALF_RAISED = np.array([0.41, 1.16, -0.47, 0.90, 0.23, -0.15, 0.60], dtype=np.float64)
LEFT_ARM_HOLD_RAMP_SECONDS = 5.0


def capture_left_pose(measured_arm14: np.ndarray, lower: np.ndarray, upper: np.ndarray) -> np.ndarray:
    """Return a safe, independent seven-joint snapshot of the measured left arm."""
    measured_arm14 = np.asarray(measured_arm14, dtype=np.float64)
    lower = np.asarray(lower, dtype=np.float64)
    upper = np.asarray(upper, dtype=np.float64)
    if measured_arm14.shape != (14,) or lower.shape != (7,) or upper.shape != (7,):
        raise ValueError("expected measured_arm14=(14,), lower=(7,), upper=(7,)")
    if not np.all(np.isfinite(measured_arm14)):
        raise ValueError("measured arm pose contains a non-finite value")
    return np.clip(measured_arm14[:7], lower, upper).copy()


def apply_left_pose(arm14: np.ndarray, frozen_left7: np.ndarray) -> np.ndarray:
    """Copy an arm target and replace only its left seven joints."""
    arm14 = np.asarray(arm14, dtype=np.float64)
    frozen_left7 = np.asarray(frozen_left7, dtype=np.float64)
    if arm14.shape != (14,) or frozen_left7.shape != (7,):
        raise ValueError("expected arm14=(14,) and frozen_left7=(7,)")
    held = arm14.copy()
    held[:7] = frozen_left7
    return held


def ramp_left_pose(start_left7: np.ndarray, target_left7: np.ndarray, elapsed: float, duration: float) -> np.ndarray:
    """Linearly move from the measured pose to the hold pose, then stay there."""
    start_left7 = np.asarray(start_left7, dtype=np.float64)
    target_left7 = np.asarray(target_left7, dtype=np.float64)
    if start_left7.shape != (7,) or target_left7.shape != (7,):
        raise ValueError("expected start_left7=(7,) and target_left7=(7,)")
    if not np.isfinite(duration) or duration <= 0:
        raise ValueError("duration must be positive and finite")
    alpha = float(np.clip(elapsed / duration, 0.0, 1.0))
    return start_left7 + alpha * (target_left7 - start_left7)
