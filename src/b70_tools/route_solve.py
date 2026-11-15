"""Wheel odometry for the TA2 chassis from rosbags.
1) Fit J (3x3): wheel angular velocity = J @ [vx, vy, wz] using the recorded Cartesian command /chassis_target_vel.
2) Integrate wheel encoders through J^-1 -> pose (x forward, y left, heading), report X/Y segment endpoints.
Usage: python route_solve.py <out.json> <route_bag> [more bags for fitting...]"""
import sys, glob, json
import numpy as np
from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory

def load(bag):
    wt, wp, ct, cv, ev, prev = [], [], [], [], [], None
    for f in sorted(glob.glob(bag + "/*.mcap")):
        with open(f, "rb") as fh:
            for sch, ch, msg, dec in make_reader(fh, decoder_factories=[DecoderFactory()]).iter_decoded_messages(
                    topics=["/xr/left_hand_inputs", "/chassis/joint_states", "/chassis_target_vel"]):
                t = msg.log_time / 1e9
                if ch.topic == "/chassis/joint_states":
                    p = list(dec.position)[:3]
                    if len(p) == 3: wt.append(t); wp.append(p)
                elif ch.topic == "/chassis_target_vel":
                    d = list(dec.data)[:3]
                    if len(d) == 3: ct.append(t); cv.append(d)
                else:
                    b = list(dec.buttons)
                    if len(b) > 3:
                        if prev is not None:
                            if prev[2] == 0 and b[2] == 1: ev.append((t, "X"))
                            if prev[3] == 0 and b[3] == 1: ev.append((t, "Y"))
                        prev = b
    return np.array(wt), np.array(wp), np.array(ct), np.array(cv), ev

out, bags = sys.argv[1], sys.argv[2:]
data = [load(b) for b in bags]
# ---- fit J on 0.5 s windows
A, B = [], []
for wt, wp, ct, cv, ev in data:
    if len(wt) < 100 or len(ct) < 100: continue
    grid = np.arange(max(wt[0], ct[0]), min(wt[-1], ct[-1]), 0.5)
    W = np.stack([np.interp(grid, wt, wp[:, i]) for i in range(3)], 1)
    dt = np.diff(ct, append=ct[-1] + 0.02); dt = np.clip(dt, 0, 0.1)
    C = np.cumsum(cv * dt[:, None], 0); Cg = np.stack([np.interp(grid, ct, C[:, i]) for i in range(3)], 1)
    A.append(np.diff(Cg, axis=0)); B.append(np.diff(W, axis=0))
A = np.vstack(A); B = np.vstack(B); mov = np.abs(A).sum(1) > 1e-4
Jt, *_ = np.linalg.lstsq(A[mov], B[mov], rcond=None); J = Jt.T
pred = A[mov] @ Jt; r2 = 1 - ((B[mov] - pred) ** 2).sum(0) / ((B[mov] - B[mov].mean(0)) ** 2).sum(0)
Jinv = np.linalg.inv(J)
cmd_stats = dict(windows=int(mov.sum()), cmd_abs_max=np.abs(np.vstack([d[3] for d in data if len(d[3])])).max(0).round(3).tolist(),
                 cmd_excitation=np.abs(A[mov]).sum(0).round(2).tolist())
# ---- integrate the route bag
wt, wp, ct, cv, ev = data[0]
dW = np.diff(wp, axis=0); tw = dW @ Jinv.T          # body-frame increments [dx, dy, dth]
pose = np.zeros((len(wp), 3))
for i in range(len(tw)):
    th = pose[i, 2] + tw[i, 2] / 2; c, s = np.cos(th), np.sin(th)
    pose[i + 1] = pose[i] + [c * tw[i, 0] - s * tw[i, 1], s * tw[i, 0] + c * tw[i, 1], tw[i, 2]]
def at(t): return pose[min(np.searchsorted(wt, t), len(wt) - 1)]
segs, start = [], None
for t, k in ev:
    if k == "X": start = t
    elif start is not None:
        a, b = at(start), at(t)
        segs.append(dict(t=[round(start - wt[0], 1), round(t - wt[0], 1)], start=a.round(3).tolist(), end=b.round(3).tolist(),
                         move_cm=[round((b[0] - a[0]) * 100, 1), round((b[1] - a[1]) * 100, 1)], turn_deg=round(float(np.degrees(b[2] - a[2])), 1)))
        start = None
step = max(1, len(pose) // 600)
res = dict(J=J.round(4).tolist(), r2=r2.round(4).tolist(), fit=cmd_stats, segments=segs,
           final_heading_deg=round(float(np.degrees(pose[-1, 2])), 1),
           track=[[round(float(wt[i] - wt[0]), 2)] + pose[i].round(3).tolist() for i in range(0, len(pose), step)])
json.dump(res, open(out, "w")); res.pop("track"); print(json.dumps(res, indent=1))
