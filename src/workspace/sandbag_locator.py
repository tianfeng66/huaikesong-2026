"""Find the red sandbag in the TA2 head camera (side-by-side stereo, RGB uint8).

No depth sensor is used. Per eye: red HSV mask -> keep blobs that sit on the blue tablecloth
(rejects red floor tape / lanyards) -> pick the largest. The stereo disparity between the two
eyes is returned as an uncalibrated distance cue (larger = closer).
"""
from __future__ import annotations
import cv2
import numpy as np

RED_S_MIN, RED_V_MIN = 110, 60
BLUE_LO, BLUE_HI = (95, 80, 40), (130, 255, 255)
AREA_MIN_FRAC, AREA_MAX_FRAC = 0.0003, 0.03   # of one eye's area
BLUE_RING_MIN = 0.30                           # share of blue pixels in the ring around the blob


FILL_MIN = 0.55                                # blob area / bounding-box area (thin floor tape fails this)
DISP_RANGE = (0.015, 0.07)                     # plausible left-right shift of the sandbag, share of eye width


def _candidates(rgb: np.ndarray) -> list[dict]:
    h, w = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    red = cv2.inRange(hsv, (0, RED_S_MIN, RED_V_MIN), (8, 255, 255)) | cv2.inRange(hsv, (172, RED_S_MIN, RED_V_MIN), (180, 255, 255))
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    blue = cv2.inRange(hsv, BLUE_LO, BLUE_HI)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(red, 8)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        frac = area / (h * w)
        if not (AREA_MIN_FRAC <= frac <= AREA_MAX_FRAC):
            continue
        if not (0.5 <= bw / max(bh, 1) <= 2.0) or area / (bw * bh) < FILL_MIN:   # roughly square and solid
            continue
        blob = (labels == i).astype(np.uint8)
        k = max(5, int(0.6 * max(bw, bh))) | 1
        ring = cv2.dilate(blob, np.ones((k, k), np.uint8)) - blob
        ring_blue = float((blue[ring > 0] > 0).mean()) if ring.any() else 0.0
        if ring_blue < BLUE_RING_MIN:
            continue
        cand = dict(u=float(cents[i][0]) / w, v=float(cents[i][1]) / h, area=float(frac),
                    box=[int(x), int(y), int(bw), int(bh)], ring_blue=ring_blue)
        cand["score"] = cand["area"] * (0.5 + ring_blue) * (area / (bw * bh))
        out.append(cand)
    return sorted(out, key=lambda c: -c["score"])


def locate(head_stereo_rgb: np.ndarray) -> dict:
    """Returns {"found", "u", "v", "area", "disparity", "left", "right"}; u, v in [0, 1] of the LEFT eye."""
    w = head_stereo_rgb.shape[1] // 2
    ls, rs = _candidates(head_stereo_rgb[:, :w]), _candidates(head_stereo_rgb[:, w:])
    # Prefer a left/right pair that agrees in height and has a plausible shift: a real object on the table.
    pairs = [(l, r) for l in ls for r in rs
             if abs(l["v"] - r["v"]) < 0.03 and DISP_RANGE[0] <= l["u"] - r["u"] <= DISP_RANGE[1]]
    out = dict(found=False, left=None, right=None, u=None, v=None, area=None, disparity=None, stereo=False)
    if pairs:
        l, r = max(pairs, key=lambda p: p[0]["score"] + p[1]["score"])
        out.update(found=True, stereo=True, left=l, right=r, u=l["u"], v=l["v"], area=l["area"], disparity=l["u"] - r["u"])
    elif ls or rs:
        # One eye only (the other is blocked by an arm): usable, but lower confidence and no distance cue.
        if ls:
            out.update(found=True, left=ls[0], u=ls[0]["u"], v=ls[0]["v"], area=ls[0]["area"])
        else:
            out.update(found=True, right=rs[0], u=rs[0]["u"] + 0.04, v=rs[0]["v"], area=rs[0]["area"])
    return out


def draw(head_stereo_rgb: np.ndarray, res: dict, target: tuple[float, float] | None = None, tol: float | None = None) -> np.ndarray:
    img = head_stereo_rgb.copy(); w = img.shape[1] // 2; h = img.shape[0]
    for eye, off in (("left", 0), ("right", w)):
        d = res.get(eye)
        if d:
            x, y, bw, bh = d["box"]; cv2.rectangle(img, (x + off, y), (x + off + bw, y + bh), (0, 255, 0), 2)
    if target:
        c = (int(target[0] * w), int(target[1] * h)); cv2.drawMarker(img, c, (255, 255, 0), cv2.MARKER_CROSS, 24, 2)
        if tol:
            cv2.ellipse(img, c, (int(tol * w), int(tol * h)), 0, 0, 360, (255, 255, 0), 1)
    return img
