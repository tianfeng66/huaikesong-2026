"""Shared arm safety limits and helpers (used by safe_pose.py and guard.py).
Effort limits come from today's 154 teleoperated demonstrations (73,823 frames): about 1.5 x the 99.9th percentile of
|joint effort|, per joint, same for both arms. A limit must be exceeded continuously for HOLD_S to trip."""
import numpy as np

EFFORT_LIMIT = np.array([39.0, 17.0, 16.0, 25.0, 13.0, 4.0, 18.0])   # N*m, joints 1..7
HOLD_S = 0.30
TRACK_LIMIT = 0.30      # rad: commanded vs measured during a slow ramp; larger means the arm is blocked
TRACK_HOLD_S = 0.50
L_NAMES = [f"l_joint{i}" for i in range(1, 8)]; R_NAMES = [f"r_joint{i}" for i in range(1, 8)]


class Trip:
    """True once `bad` has been continuously true for `hold` seconds."""
    def __init__(self, hold): self.hold = hold; self.since = None
    def update(self, bad, now):
        if not bad: self.since = None; return False
        self.since = self.since or now
        return now - self.since >= self.hold


def over_effort(eff):
    """eff: 7 efforts. Returns list of (joint_no, value, limit) over the limit."""
    e = np.abs(np.asarray(eff[:7], float))
    return [(i + 1, float(e[i]), float(EFFORT_LIMIT[i])) for i in range(7) if e[i] > EFFORT_LIMIT[i]]
