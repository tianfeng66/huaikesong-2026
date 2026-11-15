#!/usr/bin/env python3
"""Ease both arms to the first frame of a recorded episode, and STOP PUSHING if an arm is blocked.

  safe_pose.py <episode.npz> [--ramp-s 10] [--yes]

Unlike the vendor tool this watches the arm while it moves:
  - commanded vs measured joint angle differs by > 0.30 rad for 0.5 s  -> blocked
  - any joint effort above its limit for 0.3 s                          -> pushing on something
On either, the command is immediately replaced by the arm's CURRENT measured pose (so it stops pressing), held 1.5 s,
and the program exits with code 8. The straight-line joint path still knows nothing about tables: do this away from them."""
import argparse, pathlib, sys, time
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent)); sys.path.insert(0, "/app")
from arm_guard import Trip, over_effort, TRACK_LIMIT, TRACK_HOLD_S, HOLD_S, L_NAMES, R_NAMES


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("npz"); ap.add_argument("--ramp-s", type=float, default=10.0)
    ap.add_argument("--yes", action="store_true"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    d = np.load(a.npz); act = d["state"].astype(float)  # measured pose; the recorded command of an idle arm is junk
    tl, tr = act[0, 0:7], act[0, 8:15]
    print("target left ", np.round(tl, 2).tolist()); print("target right", np.round(tr, 2).tolist())
    if a.dry_run: return 0
    if not a.yes: input(f"Arms will move for {a.ramp_s:.0f} s. Enter to start, Ctrl+C to abort... ")
    import rclpy
    from sensor_msgs.msg import JointState
    from std_msgs.msg import Float32
    import yaml
    cfg = yaml.safe_load(open("/app/arm_config.yml"))["arms"]
    lo = {k: np.array(cfg[k]["lower"]) for k in ("left_arm", "right_arm")}; hi = {k: np.array(cfg[k]["upper"]) for k in ("left_arm", "right_arm")}
    tl = np.clip(tl, lo["left_arm"], hi["left_arm"]); tr = np.clip(tr, lo["right_arm"], hi["right_arm"])
    rclpy.init(); n = rclpy.create_node("adam_safe_pose"); cur = {}
    n.create_subscription(JointState, "/left_arm/joint_states", lambda m: cur.update(l=(np.array(m.position[:7]), np.array(m.effort[:7]) if len(m.effort) >= 7 else np.zeros(7))), 10)
    n.create_subscription(JointState, "/right_arm/joint_states", lambda m: cur.update(r=(np.array(m.position[:7]), np.array(m.effort[:7]) if len(m.effort) >= 7 else np.zeros(7))), 10)
    pl = n.create_publisher(JointState, "/api/left_arm/joint_cmd", 10); pr = n.create_publisher(JointState, "/api/right_arm/joint_cmd", 10)
    en = n.create_publisher(Float32, "/api/fsm/enable", 10)

    def send(ql, qr):
        en.publish(Float32(data=1.0)); st = n.get_clock().now().to_msg()
        for pub, names, q, fid in ((pl, L_NAMES, ql, "left_arm"), (pr, R_NAMES, qr, "right_arm")):
            m = JointState(); m.header.stamp = st; m.header.frame_id = fid; m.name = names
            m.position = [float(x) for x in q]; m.velocity = [0.0] * 7; m.effort = [0.0] * 7; pub.publish(m)

    def relax(why):
        print(f"STOPPED: {why}. Holding the arms where they are now."); t0 = time.monotonic()
        while time.monotonic() - t0 < 1.5:
            rclpy.spin_once(n, timeout_sec=0); send(cur["l"][0], cur["r"][0]); time.sleep(0.01)

    t0 = time.monotonic()
    while len(cur) < 2:
        rclpy.spin_once(n, timeout_sec=0.1)
        if time.monotonic() - t0 > 10: print("no joint states"); return 3
    sl, sr = cur["l"][0].copy(), cur["r"][0].copy()
    print(f"biggest joint move: {np.degrees(max(np.abs(tl - sl).max(), np.abs(tr - sr).max())):.0f} deg over {a.ramp_s:.0f} s")
    trk, eff = Trip(TRACK_HOLD_S), Trip(HOLD_S); rc = 0; t0 = time.monotonic(); phase_end = a.ramp_s + 6.0
    try:
        while True:
            now = time.monotonic(); el = now - t0
            if el > phase_end: print("did not settle in time"); rc = 9; break
            al = min(el / a.ramp_s, 1.0); cl, cr = sl * (1 - al) + tl * al, sr * (1 - al) + tr * al
            send(cl, cr); rclpy.spin_once(n, timeout_sec=0); time.sleep(0.01)
            err = max(np.abs(cur["l"][0] - cl).max(), np.abs(cur["r"][0] - cr).max())
            oe = [("左臂", *x) for x in over_effort(cur["l"][1])] + [("右臂", *x) for x in over_effort(cur["r"][1])]
            if trk.update(err > TRACK_LIMIT, now):
                relax(f"arm is blocked (commanded and measured angles differ by {np.degrees(err):.0f} deg)"); rc = 8; break
            if eff.update(bool(oe), now):
                relax("joint effort too high: " + ", ".join(f"{s} 关节{j} {v:.0f}>{lim:.0f} Nm" for s, j, v, lim in oe)); rc = 8; break
            if al >= 1.0 and max(np.abs(cur["l"][0] - tl).max(), np.abs(cur["r"][0] - tr).max()) < 0.05:
                print("✓ Converged."); break
    except KeyboardInterrupt:
        relax("interrupted"); rc = 130
    n.destroy_node(); rclpy.shutdown(); return rc


if __name__ == "__main__":
    sys.exit(main())
