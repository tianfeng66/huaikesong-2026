"""Count X/Y episode markers in a TA2 rosbag2 (mcap). Read-only.
Usage: python xy_count.py <bag_dir>
Rules mirror the official converter: X (button 2) starts (X again restarts),
Y (button 3) ends; 2 more Y within 6 s of each other => discard; <30 frames (0.67 s) => discard.
"""
import sys, glob, json
from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory

bag = sys.argv[1]
X, Y = 2, 3
events = []  # (t, 'X'|'Y')
prev = None
t0 = t1 = None
for f in sorted(glob.glob(bag + "/*.mcap")):
    with open(f, "rb") as fh:
        r = make_reader(fh, decoder_factories=[DecoderFactory()])
        for sch, ch, msg, dec in r.iter_decoded_messages(topics=["/xr/left_hand_inputs"]):
            t = msg.log_time / 1e9
            t0 = t if t0 is None else t0
            t1 = t
            b = list(dec.buttons)
            if len(b) <= Y:
                continue
            if prev is not None:
                if prev[X] == 0 and b[X] == 1:
                    events.append((t, "X"))
                if prev[Y] == 0 and b[Y] == 1:
                    events.append((t, "Y"))
            prev = b

eps, start, i = [], None, 0
restarts = 0
while i < len(events):
    t, k = events[i]
    if k == "X":
        if start is not None:
            restarts += 1
        start = t
        i += 1
        continue
    if start is None:  # stray Y
        i += 1
        continue
    # Y ends episode; count following Ys within 6 s gaps
    ys, j, last = 1, i + 1, t
    while j < len(events) and events[j][1] == "Y" and events[j][0] - last <= 6:
        ys += 1; last = events[j][0]; j += 1
    dur = t - start
    status = "discard(3Y)" if ys >= 3 else ("discard(short)" if dur < 30 / 45 else ("keep(2Y?)" if ys == 2 else "keep"))
    eps.append({"start": round(start - t0, 1), "dur": round(dur, 1), "status": status})
    start = None
    i = j
keep = [e for e in eps if e["status"].startswith("keep")]
print(json.dumps({
    "bag_seconds": round((t1 - t0), 1) if t0 else 0,
    "x_presses": sum(1 for e in events if e[1] == "X"),
    "y_presses": sum(1 for e in events if e[1] == "Y"),
    "x_restarts": restarts,
    "unfinished_at_end": start is not None,
    "episodes_total": len(eps), "episodes_keep": len(keep),
    "keep_seconds": round(sum(e["dur"] for e in keep), 1),
    "episodes": eps,
}, ensure_ascii=False, indent=1))
