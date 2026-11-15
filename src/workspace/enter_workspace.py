#!/usr/bin/env python3
"""Enter the workspace before the VLA takes over. Runs in the official B70 client container.

  --mode watch     (default) print what the robot sees; publishes NOTHING
  --mode backoff   table too close for raising the arms -> drive straight back until it is far enough
  --mode approach  arms already raised -> creep until the sandbag sits where the training data had it

Motion needs --act. Without it, backoff/approach only print the command they would send.
Safety: speed capped (3 cm/s), zero velocity when the sandbag or the video is lost, hard time limit,
zero velocity on exit. The robot itself drops the target 1 s after the last command.
A person with the e-stop must stand next to the robot.
"""
import argparse, json, pathlib, sys, time
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sandbag_locator import locate          # noqa: E402
from table_check import table_metrics, judge  # noqa: E402
from servo_law import approach_cmd          # noqa: E402

RATE_HZ = 10.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["watch", "backoff", "approach"], default="watch")
    ap.add_argument("--act", action="store_true", help="really publish chassis velocity")
    ap.add_argument("--config", default=str(HERE / "workspace_config.json"))
    ap.add_argument("--openpi", default="/app", help="official client repo root (for the video receiver)")
    ap.add_argument("--video-decode", default="va")
    ap.add_argument("--seconds", type=float, default=None, help="watch: stop after this long")
    ap.add_argument("--save", default=None, help="save the last head frame (npz) here, for calibration")
    a = ap.parse_args()
    cfg = json.load(open(a.config)); lim = cfg["limit"]

    sys.path.insert(0, a.openpi)
    import rclpy
    from std_msgs.msg import Float32MultiArray
    from examples.teleavatar_v2.rtp_video_interface import RTPH265VideoInterface

    video = RTPH265VideoInterface(port=8890, payload=96, decode_backend=a.video_decode)
    video.start()
    if not video.wait_for_initial_data(timeout=15.0):
        print("NO VIDEO: is the robot pushing the stream to this host?"); video.stop(); return 2
    rclpy.init(); node = rclpy.create_node("adam_enter_workspace")
    pub = node.create_publisher(Float32MultiArray, "/api/chassis/velocity", 10) if a.act and a.mode != "watch" else None

    def send(vx, vy):
        if pub is not None:
            pub.publish(Float32MultiArray(data=[float(vx), float(vy), 0.0]))

    def stop():
        for _ in range(5):
            send(0.0, 0.0); time.sleep(0.05)

    t0 = time.monotonic(); held = None; lost = None; rc = 1; frame = None
    limit_s = {"watch": a.seconds or 1e9, "backoff": lim["backoff_max_s"], "approach": lim["approach_max_s"]}[a.mode]
    print(f"mode={a.mode} act={a.act} limit={limit_s:g}s")
    try:
        while time.monotonic() - t0 < limit_s:
            time.sleep(1.0 / RATE_HZ); rclpy.spin_once(node, timeout_sec=0)
            imgs, stamps = video.get_latest_images_with_timestamps()
            L, Rr = imgs.get("head_left_eye"), imgs.get("head_right_eye")
            fresh = L is not None and Rr is not None and time.time() - stamps.get("head_left_eye", 0) < 0.3
            if not fresh:
                send(0, 0); print("video stale -> zero velocity"); continue
            frame = np.hstack([L, Rr])
            small = np.hstack([_fit(L), _fit(Rr)])
            tm = table_metrics(L); tj = judge(tm, cfg); det = locate(small); cmd = approach_cmd(det, cfg)
            line = (f"table={tj} centre_frac={tm['centre_frac']:.3f} top_v={tm['top_v']} | sandbag="
                    + (f"u={det['u']:.3f} v={det['v']:.3f} stereo={det['stereo']}" if det["found"] else "none")
                    + f" | {cmd['reason']}")
            if a.mode == "watch":
                print(line); continue
            if a.mode == "backoff":
                if tj in ("far", "clear"):
                    held = held or time.monotonic()
                    send(0, 0); print(line + " | far enough")
                    if time.monotonic() - held >= cfg["hold_s"]: rc = 0; print("RESULT: OK to raise arms"); break
                elif tj == "uncalibrated":
                    send(0, 0); print(line + " | table thresholds not calibrated: refusing to move"); rc = 3; break
                else:
                    held = None; send(-abs(lim["backoff_vx"]), 0); print(line + f" | backing off vx={-abs(lim['backoff_vx']):+.3f}")
                continue
            # approach
            if not det["found"]:
                lost = lost or time.monotonic(); send(0, 0); held = None
                print(line + " | zero velocity"); continue
            lost = None
            if cmd["on_target"]:
                held = held or time.monotonic(); send(0, 0); print(line)
                if time.monotonic() - held >= cfg["hold_s"]: rc = 0; print("RESULT: IN WORKSPACE"); break
            else:
                held = None; send(cmd["vx"], cmd["vy"]); print(line + f" | vx={cmd['vx']:+.3f} vy={cmd['vy']:+.3f}")
        else:
            print("RESULT: TIME LIMIT reached, stopped" if a.mode != "watch" else "watch finished")
            rc = 0 if a.mode == "watch" else 4
    except KeyboardInterrupt:
        print("interrupted")
    finally:
        stop()
        if a.save and frame is not None:
            np.savez_compressed(a.save, head=frame); print("saved", a.save)
        video.stop(); node.destroy_node(); rclpy.shutdown()
    return rc


def _fit(eye):
    import cv2
    return cv2.resize(eye, (480, 480), interpolation=cv2.INTER_AREA)


if __name__ == "__main__":
    sys.exit(main())
