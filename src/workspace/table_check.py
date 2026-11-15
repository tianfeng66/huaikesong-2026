"""How close is the blue-cloth table? From one head-camera eye (RGB uint8). No depth sensor.

Two uncalibrated cues, both grow as the robot gets closer:
  blue_frac : share of the eye covered by blue cloth
  top_v     : image row (0 = top, 1 = bottom) where the table's far edge sits, centre columns
Thresholds live in workspace_config.json and must be calibrated on site (see README)."""
from __future__ import annotations
import cv2
import numpy as np

BLUE_LO, BLUE_HI = (95, 80, 40), (130, 255, 255)


def table_metrics(eye_rgb: np.ndarray) -> dict:
    img = cv2.resize(eye_rgb, (480, 480), interpolation=cv2.INTER_AREA)
    blue = cv2.inRange(cv2.cvtColor(img, cv2.COLOR_RGB2HSV), BLUE_LO, BLUE_HI) > 0
    centre = blue[:, 168:408]                      # u 0.35 .. 0.85: in front of the robot
    rows = centre.mean(axis=1)
    hit = np.where(rows > 0.5)[0]
    return dict(blue_frac=float(blue.mean()), centre_frac=float(centre.mean()),
                top_v=float(hit[0] / 480) if len(hit) else None, seen=bool(len(hit) > 10))


def judge(m: dict, cfg: dict) -> str:
    """'clear' (no table ahead) | 'far' (safe to raise arms) | 'near' (back off first) | 'uncalibrated'."""
    if not m["seen"]:
        return "clear"
    t = cfg.get("table", {})
    if not t.get("calibrated"):
        return "uncalibrated"
    return "far" if m["centre_frac"] <= t["raise_ok_centre_frac"] else "near"
