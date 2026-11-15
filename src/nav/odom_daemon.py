#!/usr/bin/env python3
"""Live wheel odometry for the map. Runs inside the B70 client container all the time (no commands are published).
Integrates /chassis/joint_states through the calibrated wheel matrix and writes the pose 5 times a second to
NAV_STATE (default /outputs/nav_pose.json). Works in VR mode and in API mode alike.
Someone else rewriting the file (goto.py --reset) is adopted as the new truth."""
import json, os, pathlib, time
import numpy as np
import rclpy
from sensor_msgs.msg import JointState

HERE = pathlib.Path(__file__).resolve().parent
CFG = json.load(open(HERE / "waypoints.json"))
JINV = np.linalg.inv(np.array(CFG["J_wheel_from_cmd"])); WRAP = float(CFG["encoder_wrap_rad"])
STATE = pathlib.Path(os.environ.get("NAV_STATE", "/outputs/nav_pose.json"))


def read():
    try:
        return json.load(open(STATE))
    except Exception:
        return None


def main():
    rclpy.init(); node = rclpy.create_node("adam_nav_odom")
    s = {"last": None, "pose": None, "t": 0.0, "known": False, "moved": 0.0}
    d = read()
    if d: s["pose"] = np.array([d["right_m"], d["forward_m"], d["heading_rad"]]); s["known"] = bool(d.get("known", True))
    else: s["pose"] = np.zeros(3)

    def cb(m):
        if len(m.position) < 3: return
        p = np.array(m.position[:3], float); s["t"] = time.time()
        if s["last"] is not None:
            dw = p - s["last"]; dw -= WRAP * np.round(dw / WRAP); b = JINV @ dw
            th = s["pose"][2] + b[2] / 2; c, sn = np.cos(th), np.sin(th)
            s["pose"] = s["pose"] + np.array([c * b[0] - sn * b[1], sn * b[0] + c * b[1], b[2]]); s["moved"] += float(np.hypot(b[0], b[1]))
        s["last"] = p
    node.create_subscription(JointState, "/chassis/joint_states", cb, 50)
    wrote = 0.0; my_mtime = 0.0; speed_ref = (time.time(), 0.0); speed = 0.0
    while rclpy.ok():
        rclpy.spin_once(node, timeout_sec=0.05)
        now = time.time()
        if now - wrote < 0.2: continue
        try:  # adopt an external reset
            mt = STATE.stat().st_mtime
            if my_mtime and abs(mt - my_mtime) > 1e-6:
                d = read()
                if d and d.get("src") != "odom":
                    s["pose"] = np.array([d["right_m"], d["forward_m"], d["heading_rad"]]); s["known"] = True
        except FileNotFoundError:
            pass
        if now - speed_ref[0] >= 1.0: speed = (s["moved"] - speed_ref[1]) / (now - speed_ref[0]); speed_ref = (now, s["moved"])
        tmp = STATE.with_suffix(".tmp")
        json.dump({"src": "odom", "right_m": float(s["pose"][0]), "forward_m": float(s["pose"][1]), "heading_rad": float(s["pose"][2]),
                   "known": s["known"], "epoch": now, "enc_age": round(now - s["t"], 2) if s["t"] else None,
                   "speed_cm_s": round(speed * 100, 1), "at": time.strftime("%H:%M:%S")}, open(tmp, "w"))
        os.replace(tmp, STATE); my_mtime = STATE.stat().st_mtime; wrote = now


if __name__ == "__main__":
    main()
