"""save_pose.py <out.npz> : store the arms' measured joint positions right now as a named pose (read-only, nothing moves).
The file has the same layout as the start-pose files, so safe_pose.py can ease the arms back to it later."""
import sys, time, numpy as np, rclpy
from sensor_msgs.msg import JointState


def main():
    rclpy.init(); n = rclpy.create_node("adam_save_pose"); cur = {}
    n.create_subscription(JointState, "/left_arm/joint_states", lambda m: cur.update(l=np.array(m.position[:7])), 10)
    n.create_subscription(JointState, "/right_arm/joint_states", lambda m: cur.update(r=np.array(m.position[:7])), 10)
    t0 = time.monotonic()
    while len(cur) < 2 and time.monotonic() - t0 < 8: rclpy.spin_once(n, timeout_sec=0.1)
    n.destroy_node(); rclpy.shutdown()
    if len(cur) < 2: print("NO JOINT DATA: is the robot on and the client started?"); return 2
    s = np.zeros((1, 76), dtype=np.float32); s[0, 0:7] = cur["l"]; s[0, 8:15] = cur["r"]
    np.savez(sys.argv[1], state=s, action=s, fps=45)
    print("SAVED left", np.round(cur["l"], 2).tolist(), "right", np.round(cur["r"], 2).tolist()); return 0


if __name__ == "__main__":
    sys.exit(main())
