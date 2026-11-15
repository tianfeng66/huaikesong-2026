#!/usr/bin/env python3
"""Live wheel odometry for the map. Runs inside the B70 client container all the time (no commands are published).
Integrates /chassis/joint_states through the calibrated wheel matrix and writes the pose 5 times a second to
NAV_STATE (default /outputs/nav_pose.json). Works in VR mode and in API mode alike.
Someone else rewriting the file (goto.py --reset) is adopted as the new truth."""
import json, os, pathlib, time
import numpy as np
import rclpy
from sensor_msgs.msg import JointState, Joy

HERE = pathlib.Path(__file__).resolve().parent
CFG = json.load(open(HERE / "waypoints.json"))
JINV = np.linalg.inv(np.array(CFG["J_wheel_from_cmd"])); WRAP = float(CFG["encoder_wrap_rad"])
STATE = pathlib.Path(os.environ.get("NAV_STATE", "/outputs/nav_pose.json"))
MARKS = STATE.with_name("nav_marks.json")     # VR-controller calibration session: written by the control panel, marks appended here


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
    arm = {"l": None, "r": None, "gl": None, "gr": None, "t": 0.0}     # arm joint angles, only relayed to the panel's 3D view

    def arm_cb(key, n):
        def f(m):
            if len(m.position) >= n: arm[key] = [round(float(x), 3) for x in m.position[:n]]; arm["t"] = time.time()
        return f
    node.create_subscription(JointState, "/left_arm/joint_states", arm_cb("l", 7), 5)
    node.create_subscription(JointState, "/right_arm/joint_states", arm_cb("r", 7), 5)
    node.create_subscription(JointState, "/left_gripper/joint_states", arm_cb("gl", 1), 5)
    node.create_subscription(JointState, "/right_gripper/joint_states", arm_cb("gr", 1), 5)
    joy = {"prev": None, "x": 0, "y": 0}

    def joy_cb(m):                      # left controller: buttons[2] = X, buttons[3] = Y (same as the recording platform)
        b = list(m.buttons)
        if len(b) < 4: return
        if joy["prev"] is not None:
            if joy["prev"][2] == 0 and b[2] == 1: joy["x"] += 1
            if joy["prev"][3] == 0 and b[3] == 1: joy["y"] += 1
        joy["prev"] = b
    node.create_subscription(Joy, "/xr/left_hand_inputs", joy_cb, 20)

    def handle_marks(speed_cm_s):
        """X = 'the robot is standing on the next mark of the list'; first X of a session = origin. Y = undo the last mark."""
        nx, ny = joy["x"], joy["y"]; joy["x"] = joy["y"] = 0
        if not (nx or ny): return
        try:
            d = json.load(open(MARKS))
        except Exception:
            return
        if not d.get("active"): return
        marks = d.setdefault("marks", []); seq = d.get("seq", [])
        for _ in range(ny):
            if marks: marks.pop()
        for _ in range(nx):
            if speed_cm_s > 1.5:
                d["last_msg"] = time.strftime("%H:%M:%S") + " 车还在动，这次 X 没有记录"; continue
            if len(marks) >= len(seq):
                d["last_msg"] = time.strftime("%H:%M:%S") + " 顺序表已经走完，多按的 X 没有记录"; continue
            label = seq[len(marks)]
            if not marks:                               # first mark of the session defines the origin
                s["pose"] = np.zeros(3); s["known"] = True
            marks.append({"wp": label, "right_cm": round(float(s["pose"][0]) * 100, 1), "forward_cm": round(float(s["pose"][1]) * 100, 1),
                          "heading_deg": round(float(np.degrees(s["pose"][2])), 1), "t": time.strftime("%H:%M:%S"), "who": "手柄X"})
            d["last_msg"] = time.strftime("%H:%M:%S") + f" 已记录 {label}"
        tmp = MARKS.with_suffix(".tmp"); json.dump(d, open(tmp, "w"), ensure_ascii=False); os.replace(tmp, MARKS)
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
        handle_marks(speed * 100)
        tmp = STATE.with_suffix(".tmp")
        json.dump({"src": "odom", "right_m": float(s["pose"][0]), "forward_m": float(s["pose"][1]), "heading_rad": float(s["pose"][2]),
                   "known": s["known"], "epoch": now, "enc_age": round(now - s["t"], 2) if s["t"] else None,
                   "speed_cm_s": round(speed * 100, 1), "at": time.strftime("%H:%M:%S"),
                   "arm_l": arm["l"], "arm_r": arm["r"], "grip_l": (arm["gl"] or [0])[0], "grip_r": (arm["gr"] or [0])[0],
                   "arm_age": round(now - arm["t"], 2) if arm["t"] else None}, open(tmp, "w"))
        os.replace(tmp, STATE); my_mtime = STATE.stat().st_mtime; wrote = now


if __name__ == "__main__":
    main()
