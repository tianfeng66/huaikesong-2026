#!/usr/bin/env python3
"""Enter the workspace before the VLA takes over. Runs in the official B70 client container.

  --mode watch     (default) print what the robot sees; publishes NOTHING
  --mode backoff   table too close for raising the arms -> drive straight back until it is far enough
  --mode approach  arms already raised -> creep until the sandbag sits where the training data had it
  --mode teach     publishes NOTHING. Drive by VR joystick, stop, press X: stores what the camera reads there
                   (table share, sandbag position, odometry) in /outputs/ws/teach.json. Y = undo the last one.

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
    ap.add_argument("--mode", choices=["watch", "backoff", "approach", "teach"], default="watch")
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

    if a.mode == "teach":
        rc = teach(a, cfg, node, video); video.stop(); node.destroy_node(); rclpy.shutdown(); return rc

    def send(vx, vy):
        if pub is not None:
            pub.publish(Float32MultiArray(data=[float(-vy), float(vx), 0.0]))   # topic order is [lateral(+right), forward, yaw], same as nav/goto.py; vy here is +left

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


TEACH_STEPS = ["P2 绿区工作位", "P3 红区工作位", "P1 抬手极限位（再往前抬手会碰桌子）"]


def teach(a, cfg, node, video):
    """Never moves the robot. X on the left controller = record the current view; Y = undo."""
    import collections, rclpy
    from sensor_msgs.msg import Joy
    out = pathlib.Path("/outputs/ws/teach.json")
    ev = []; prev = [None]

    def joy(m):
        b = list(m.buttons)
        if len(b) > 3 and prev[0] is not None:
            if prev[0][2] == 0 and b[2] == 1: ev.append("X")
            if prev[0][3] == 0 and b[3] == 1: ev.append("Y")
        prev[0] = b
    node.create_subscription(Joy, "/xr/left_hand_inputs", joy, 20)
    buf = collections.deque(maxlen=10); recs = []
    limit = a.seconds or 900
    print(f"TEACH: 只记录，不发任何底盘指令。用摇杆开到位置，停稳，按左手柄 X 记录；按 Y 撤销。限时 {limit:g} 秒。")
    print(f"TEACH 下一个：{TEACH_STEPS[0]}")
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        time.sleep(1.0 / RATE_HZ); rclpy.spin_once(node, timeout_sec=0)
        imgs, stamps = video.get_latest_images_with_timestamps()
        L, Rr = imgs.get("head_left_eye"), imgs.get("head_right_eye")
        if L is not None and Rr is not None and time.time() - stamps.get("head_left_eye", 0) < 0.3:
            tm = table_metrics(L); det = locate(np.hstack([_fit(L), _fit(Rr)]))
            buf.append((tm["centre_frac"], tm["top_v"] if tm["top_v"] is not None else np.nan, tm["blue_frac"],
                        det["u"] if det["found"] else np.nan, det["v"] if det["found"] else np.nan))
        while ev:
            e = ev.pop(0)
            if e == "Y":
                if recs: recs.pop(); print(f"TEACH 已撤销，还剩 {len(recs)} 条")
            elif len(buf) < 5:
                print("TEACH 画面不新鲜，没记上：检查视频推流后再按 X")
            else:
                m = np.nanmedian(np.array(buf, dtype=float), axis=0)
                pose = {}
                try: pose = json.load(open("/outputs/nav/nav_pose.json"))
                except Exception: pass
                name = TEACH_STEPS[len(recs)] if len(recs) < len(TEACH_STEPS) else f"额外点 {len(recs) + 1}"
                f = lambda x: None if np.isnan(x) else round(float(x), 3)
                recs.append(dict(name=name, t=time.strftime("%H:%M:%S"), centre_frac=f(m[0]), top_v=f(m[1]), blue_frac=f(m[2]),
                                 sandbag_u=f(m[3]), sandbag_v=f(m[4]),
                                 right_cm=round(pose.get("right_m", 0) * 100, 1) if pose else None,
                                 forward_cm=round(pose.get("forward_m", 0) * 100, 1) if pose else None))
                r = recs[-1]
                print(f"TEACH 已记录 {len(recs)}：{name} | 桌布占比 {r['centre_frac']} | 沙包 u={r['sandbag_u']} v={r['sandbag_v']} | 里程计 右{r['right_cm']} 前{r['forward_cm']}")
                nxt = TEACH_STEPS[len(recs)] if len(recs) < len(TEACH_STEPS) else "三个点都记完了，可以点「停」；想多记就继续按 X"
                print(f"TEACH 下一个：{nxt}")
            json.dump(recs, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"TEACH 结束，共 {len(recs)} 条，保存在 {out}")
    return 0


def _fit(eye):
    import cv2
    return cv2.resize(eye, (480, 480), interpolation=cv2.INTER_AREA)


if __name__ == "__main__":
    sys.exit(main())
