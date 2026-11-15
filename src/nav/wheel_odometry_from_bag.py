"""Wheel odometry, v2. J is fitted from two COMMAND topics that are exact copies of each other in different units:
/chassis_target_vel [c0 lateral, c1 forward, c2 yaw] (m/s, m/s, rad/s)  ->  /chassis/joint_cmd velocity (3 wheels, rad/s).
Measured wheel angles (/chassis/joint_states) are then pushed through J^-1 and integrated.
Usage: python route_solve2.py <out.json> <route_bag> [more bags for fitting J...]"""
import sys, glob, json
import numpy as np
from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory

def load(bag):
    wt, wp, ct, cv, jt, jv, ev, prev = [], [], [], [], [], [], [], None
    for f in sorted(glob.glob(bag + "/*.mcap")):
        with open(f, "rb") as fh:
            for sch, ch, msg, dec in make_reader(fh, decoder_factories=[DecoderFactory()]).iter_decoded_messages(
                    topics=["/xr/left_hand_inputs", "/chassis/joint_states", "/chassis_target_vel", "/chassis/joint_cmd"]):
                t = msg.log_time / 1e9
                if ch.topic == "/chassis/joint_states":
                    p = list(dec.position)[:3]
                    if len(p) == 3: wt.append(t); wp.append(p)
                elif ch.topic == "/chassis_target_vel":
                    d = list(dec.data)[:3]
                    if len(d) == 3: ct.append(t); cv.append(d)
                elif ch.topic == "/chassis/joint_cmd":
                    v = list(dec.velocity)[:3]
                    if len(v) == 3: jt.append(t); jv.append(v)
                else:
                    b = list(dec.buttons)
                    if len(b) > 3:
                        if prev is not None:
                            if prev[2] == 0 and b[2] == 1: ev.append((t, "X"))
                            if prev[3] == 0 and b[3] == 1: ev.append((t, "Y"))
                        prev = b
    return [np.array(a) for a in (wt, wp, ct, cv, jt, jv)] + [ev]

out, bags = sys.argv[1], sys.argv[2:]
data = [load(b) for b in bags]
A, B = [], []
for wt, wp, ct, cv, jt, jv, ev in data:
    if len(ct) < 50 or len(jt) < 50: continue
    idx = np.clip(np.searchsorted(ct, jt), 0, len(ct) - 1)        # the target published just before each wheel command
    ok = np.abs(ct[idx] - jt) < 0.05
    A.append(cv[idx][ok]); B.append(jv[ok])
A = np.vstack(A) if A else np.zeros((0, 3)); B = np.vstack(B) if B else np.zeros((0, 3)); mov = np.abs(A).sum(1) > 1e-3
Jt = np.linalg.lstsq(A[mov], B[mov], rcond=None)[0] if mov.sum() > 10 else np.zeros((3, 3))
J_CAL = np.array([[-4.971, 8.655, 4.039], [-5.027, -8.605, 4.039], [9.998, -0.05, 4.039]])  # calibrated 11-15 from rec 084734 + 083740
J = Jt.T if abs(np.linalg.det(Jt)) > 1.0 else J_CAL; Jt = J.T; Jinv = np.linalg.inv(J)
resid = B[mov] - A[mov] @ Jt; r2 = 1 - (resid ** 2).sum(0) / (((B[mov] - B[mov].mean(0)) ** 2).sum(0) + 1e-9) if mov.sum() > 10 else np.zeros(3)
wt, wp, ct, cv, jt, jv, ev = data[0]
dwp = np.diff(wp, axis=0); P8 = 8 * np.pi; dwp -= P8 * np.round(dwp / P8)   # encoders wrap every 8*pi rad
tw = dwp @ Jinv.T                               # per-sample body increments [lateral, forward, yaw]
pose = np.zeros((len(wp), 3))                                   # world: [lateral, forward, heading]; start = origin
for i in range(len(tw)):
    th = pose[i, 2] + tw[i, 2] / 2; c, s = np.cos(th), np.sin(th)
    pose[i + 1] = pose[i] + [c * tw[i, 0] - s * tw[i, 1], s * tw[i, 0] + c * tw[i, 1], tw[i, 2]]
def at(t): return pose[min(np.searchsorted(wt, t), len(wt) - 1)]
def cmd_int(a, b):
    m = (ct >= a) & (ct <= b); 
    return (cv[m][:-1] * np.diff(ct[m])[:, None]).sum(0) if m.sum() > 1 else np.zeros(3)
segs, start = [], None
for t, k in ev:
    if k == "X": start = t
    elif start is not None:
        a, b = at(start), at(t)
        segs.append(dict(t=[round(start - wt[0], 1), round(t - wt[0], 1)], start_cm=(a[:2] * 100).round(1).tolist(), end_cm=(b[:2] * 100).round(1).tolist(),
                         lateral_cm=round((b[0] - a[0]) * 100, 1), forward_cm=round((b[1] - a[1]) * 100, 1),
                         turn_deg=round(float(np.degrees(b[2] - a[2])), 1), heading_end_deg=round(float(np.degrees(b[2])), 1),
                         commanded_cm_deg=[round(float(x), 1) for x in (cmd_int(start, t) * [100, 100, 57.3])]))
        start = None
marks = [dict(t=round(t - wt[0], 1), right_cm=round(float(at(t)[0]) * 100, 1), forward_cm=round(float(at(t)[1]) * 100, 1), heading_deg=round(float(np.degrees(at(t)[2])), 1)) for t, k in ev if k == "X"]
step = max(1, len(pose) // 800)
res = dict(J=J.round(3).tolist(), r2=r2.round(5).tolist(), fit_samples=int(mov.sum()), cmd_abs_max=np.abs(A).max(0).round(3).tolist(),
           segments=segs, marks=marks, final=dict(lateral_cm=round(pose[-1, 0] * 100, 1), forward_cm=round(pose[-1, 1] * 100, 1), heading_deg=round(float(np.degrees(pose[-1, 2])), 1)),
           track=[[round(float(wt[i] - wt[0]), 2), round(pose[i, 0] * 100, 1), round(pose[i, 1] * 100, 1), round(float(np.degrees(pose[i, 2])), 1)] for i in range(0, len(pose), step)])
json.dump(res, open(out, "w")); res.pop("track"); print(json.dumps(res, indent=1))
