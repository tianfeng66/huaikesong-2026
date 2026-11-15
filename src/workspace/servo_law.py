"""Pure control law for the last-metre approach (no ROS here, so it can be tested offline)."""
from __future__ import annotations
import numpy as np


def approach_cmd(det: dict, cfg: dict) -> dict:
    """det = sandbag_locator.locate(...) result. Returns vx, vy (m/s), errors, and whether the sandbag is on target."""
    if not det["found"]:
        return dict(vx=0.0, vy=0.0, on_target=False, reason="sandbag not seen", eu=None, ev=None)
    t, tol, g, s, lim = cfg["target"], cfg["tolerance"], cfg["gain"], cfg["sign"], cfg["limit"]
    eu = det["u"] - t["u"]          # > 0: sandbag is to the right of where it should be
    ev = t["v"] - det["v"]          # > 0: sandbag is higher in the image than it should be = too far away
    on = abs(eu) <= tol["u"] and abs(ev) <= tol["v"]
    vx = 0.0 if abs(ev) <= tol["v"] else float(np.clip(s["vx"] * g["vx_per_v"] * ev, -lim["vx"], lim["vx"]))
    vy = 0.0 if abs(eu) <= tol["u"] else float(np.clip(s["vy"] * g["vy_per_u"] * eu, -lim["vy"], lim["vy"]))
    hint = []
    if abs(eu) > tol["u"]: hint.append("sandbag right of target" if eu > 0 else "sandbag left of target")
    if abs(ev) > tol["v"]: hint.append("too far" if ev > 0 else "too close")
    return dict(vx=vx, vy=vy, on_target=on, reason="on target" if on else ", ".join(hint), eu=eu, ev=ev)
