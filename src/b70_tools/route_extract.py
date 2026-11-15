"""From a TA2 rosbag2 (mcap): X/Y-marked segments + chassis wheel motion per segment. Read-only.
Usage: python route_extract.py <bag_dir> <out.json>"""
import sys, glob, json
import numpy as np
from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory

bag, out = sys.argv[1], sys.argv[2]
X, Y = 2, 3
ev, prev = [], None
ws_t, ws_p, ws_v, cmd_t, cmd_v = [], [], [], [], []
topics = ["/xr/left_hand_inputs", "/chassis/joint_states", "/chassis/joint_cmd"]
t0 = None
for f in sorted(glob.glob(bag + "/*.mcap")):
    with open(f, "rb") as fh:
        for sch, ch, msg, dec in make_reader(fh, decoder_factories=[DecoderFactory()]).iter_decoded_messages(topics=topics):
            t = msg.log_time / 1e9; t0 = t if t0 is None else t0
            if ch.topic == "/xr/left_hand_inputs":
                b = list(dec.buttons)
                if len(b) > Y:
                    if prev is not None:
                        if prev[X] == 0 and b[X] == 1: ev.append((t, "X"))
                        if prev[Y] == 0 and b[Y] == 1: ev.append((t, "Y"))
                    prev = b
            elif ch.topic == "/chassis/joint_states":
                p = list(dec.position)[:3]; v = list(dec.velocity)[:3]
                if len(p) == 3:
                    ws_t.append(t); ws_p.append(p); ws_v.append(v if len(v) == 3 else [0, 0, 0])
            else:
                v = list(dec.velocity)[:3] or list(dec.position)[:3]
                if len(v) == 3: cmd_t.append(t); cmd_v.append(v)
ws_t = np.array(ws_t); ws_p = np.array(ws_p); ws_v = np.array(ws_v)
# unwrap in case positions are angles that wrap
span = float(np.ptp(ws_p)) if len(ws_p) else 0
def at(t):
    i = min(np.searchsorted(ws_t, t), len(ws_t) - 1); return ws_p[i]
segs, start, i = [], None, 0
while i < len(ev):
    t, k = ev[i]
    if k == "X": start = t; i += 1; continue
    if start is None: i += 1; continue
    ys, j, last = 1, i + 1, t
    while j < len(ev) and ev[j][1] == "Y" and ev[j][0] - last <= 6: ys += 1; last = ev[j][0]; j += 1
    m = (ws_t >= start) & (ws_t <= t)
    segs.append(dict(start=round(start - t0, 2), end=round(t - t0, 2), dur=round(t - start, 2), discard=ys >= 3,
                     dwheel=(at(t) - at(start)).round(4).tolist(),
                     path=np.abs(np.diff(ws_p[m], axis=0)).sum(0).round(3).tolist() if m.sum() > 1 else [0, 0, 0],
                     vmax=np.abs(ws_v[m]).max(0).round(3).tolist() if m.any() else [0, 0, 0]))
    start = None; i = j
json.dump(dict(bag=bag.rstrip("/").split("/")[-1], seconds=round(float(ws_t[-1] - t0), 1) if len(ws_t) else 0,
               x=sum(1 for e in ev if e[1] == "X"), y=sum(1 for e in ev if e[1] == "Y"), events=[(round(t - t0, 2), k) for t, k in ev],
               wheel_msgs=len(ws_t), wheel_rate=round(len(ws_t) / max(ws_t[-1] - ws_t[0], 1e-6), 1) if len(ws_t) > 1 else 0,
               wheel_total=(ws_p[-1] - ws_p[0]).round(3).tolist() if len(ws_p) else None,
               wheel_path=np.abs(np.diff(ws_p, axis=0)).sum(0).round(2).tolist() if len(ws_p) > 1 else None,
               wheel_pos_range=[ws_p.min(0).round(2).tolist(), ws_p.max(0).round(2).tolist()] if len(ws_p) else None,
               cmd_msgs=len(cmd_t), segments=segs), open(out, "w"), indent=1)
d = json.load(open(out)); print(d["bag"][4:19], f"{d['seconds']}s X{d['x']} Y{d['y']} wheel_path={d['wheel_path']} segs={len(segs)}")
for s in segs: print("   ", s)
