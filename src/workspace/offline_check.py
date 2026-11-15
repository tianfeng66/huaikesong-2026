"""Replay the watch logic on recorded episodes (no robot): what would the program say at frame 0?"""
import sys, json, glob, pathlib, collections
import av, numpy as np
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
from sandbag_locator import locate
from table_check import table_metrics
from servo_law import approach_cmd
cfg = json.load(open(HERE / "workspace_config.json")); DS = pathlib.Path(sys.argv[1]); c = collections.Counter(); tm = []; cmds = []
for f in sorted(glob.glob(str(DS / "videos/chunk-000/observation.images.head_camera/*.mp4"))):
    with av.open(f) as v: fr = next(v.decode(video=0)).to_ndarray(format="rgb24")
    w = fr.shape[1] // 2; m = table_metrics(fr[:, :w]); tm.append((m["centre_frac"], m["top_v"] or -1, m["blue_frac"]))
    cmd = approach_cmd(locate(fr), cfg); c["on target" if cmd["on_target"] else cmd["reason"]] += 1
    if cmd["eu"] is not None: cmds.append((abs(cmd["vx"]), abs(cmd["vy"])))
tm = np.array(tm); cmds = np.array(cmds)
print(json.dumps(dict(decisions=dict(c), centre_frac_p5_p50_p95=np.percentile(tm[:, 0], [5, 50, 95]).round(3).tolist(),
      top_v_p5_p50_p95=np.percentile(tm[:, 1], [5, 50, 95]).round(3).tolist(), blue_frac_p5_p50_p95=np.percentile(tm[:, 2], [5, 50, 95]).round(3).tolist(),
      max_cmd=cmds.max(0).round(3).tolist()), indent=1, ensure_ascii=False))
