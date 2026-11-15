#!/usr/bin/env python3
"""Effort watchdog while the model drives the arms. Read-only until it trips.
  guard.py <seconds>
If any arm joint effort stays above its limit for 0.3 s: send Ctrl+C to the running policy client (main.py), then command
both arms to their CURRENT measured pose for 1.5 s so they stop pressing. Writes what happened to /outputs/guard.log."""
import pathlib, subprocess, sys, time
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from arm_guard import Trip, over_effort, HOLD_S, L_NAMES, R_NAMES
import rclpy
from sensor_msgs.msg import JointState
from std_msgs.msg import Float32

dur = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
log = open("/outputs/guard.log", "a")
def say(s): log.write(time.strftime("%H:%M:%S ") + s + "\n"); log.flush(); print(s, flush=True)
rclpy.init(); n = rclpy.create_node("adam_effort_guard"); cur = {}
n.create_subscription(JointState, "/left_arm/joint_states", lambda m: cur.update(l=(np.array(m.position[:7]), np.array(m.effort[:7]) if len(m.effort) >= 7 else np.zeros(7))), 10)
n.create_subscription(JointState, "/right_arm/joint_states", lambda m: cur.update(r=(np.array(m.position[:7]), np.array(m.effort[:7]) if len(m.effort) >= 7 else np.zeros(7))), 10)
trip = Trip(HOLD_S); t0 = time.monotonic(); peak = np.zeros(14); say(f"guard armed for {dur:.0f} s")
while time.monotonic() - t0 < dur:
    rclpy.spin_once(n, timeout_sec=0.02)
    if len(cur) < 2: continue
    peak = np.maximum(peak, np.abs(np.concatenate([cur["l"][1], cur["r"][1]])))
    oe = [("左臂", *x) for x in over_effort(cur["l"][1])] + [("右臂", *x) for x in over_effort(cur["r"][1])]
    if trip.update(bool(oe), time.monotonic()):
        say("GUARD TRIPPED: " + ", ".join(f"{s} 关节{j} {v:.0f}>{lim:.0f} Nm" for s, j, v, lim in oe) + " -> stopping the model")
        subprocess.run(["pkill", "-INT", "-f", "examples/teleavatar_v2/main.py"]); time.sleep(0.4)
        pl = n.create_publisher(JointState, "/api/left_arm/joint_cmd", 10); pr = n.create_publisher(JointState, "/api/right_arm/joint_cmd", 10)
        en = n.create_publisher(Float32, "/api/fsm/enable", 10); t1 = time.monotonic()
        while time.monotonic() - t1 < 1.5:
            rclpy.spin_once(n, timeout_sec=0); en.publish(Float32(data=1.0)); st = n.get_clock().now().to_msg()
            for pub, names, q in ((pl, L_NAMES, cur["l"][0]), (pr, R_NAMES, cur["r"][0])):
                m = JointState(); m.header.stamp = st; m.name = names; m.position = [float(x) for x in q]; m.velocity = [0.0] * 7; m.effort = [0.0] * 7; pub.publish(m)
            time.sleep(0.01)
        say("arms commanded to hold their current pose"); break
say("peak |effort| L " + str(np.round(peak[:7], 1).tolist()) + " R " + str(np.round(peak[7:], 1).tolist()))
n.destroy_node(); rclpy.shutdown()
