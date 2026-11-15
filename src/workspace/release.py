#!/usr/bin/env python3
"""Open one gripper (drop what it holds). Arms are not commanded: they keep holding their last pose.
UNTESTED on the robot (2026-11-15): check with a person at the e-stop before trusting it.
  release.py right|left [seconds]"""
import sys, time
import rclpy
from std_msgs.msg import Float32
hand = sys.argv[1] if len(sys.argv) > 1 else "right"; dur = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
assert hand in ("right", "left")
rclpy.init(); n = rclpy.create_node("adam_release")
g = n.create_publisher(Float32, f"/api/{hand}_gripper/cmd", 10); en = n.create_publisher(Float32, "/api/fsm/enable", 10)
t0 = time.monotonic()
while time.monotonic() - t0 < dur:
    g.publish(Float32(data=0.0)); en.publish(Float32(data=1.0)); rclpy.spin_once(n, timeout_sec=0); time.sleep(0.02)
print(f"RELEASED {hand}"); n.destroy_node(); rclpy.shutdown()
