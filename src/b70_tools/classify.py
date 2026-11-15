"""Classify episodes; print indices to drop. Keep = right-hand grasp (right gripper effort open->closed), left gripper idle, 2s<=len<=30s.
Usage: python classify.py <dataset_dir>   -> writes <dataset_dir>/../<name>.clean.json"""
import sys, glob, json, numpy as np, pandas as pd
d = sys.argv[1].rstrip("/")
rep = []
for f in sorted(glob.glob(d + "/data/chunk-*/episode_*.parquet")):
    df = pd.read_parquet(f, columns=["action"]); a = np.stack(df["action"].to_numpy())
    ep = int(f[-14:-8]); sec = len(a) / 45
    r_close = a[0, 47] > 1.0 and a[-1, 47] < -1.0
    l_act = (a[:, 39].max() - a[:, 39].min()) > 0.3
    r_act = (a[:, 47].max() - a[:, 47].min()) > 0.3
    chassis = float(np.abs(a[:, 73:76]).max())
    why = []
    if sec < 2.0: why.append("short")
    if sec > 30: why.append("long")
    if l_act: why.append("left_hand")
    if not r_close: why.append("no_right_grasp" if not r_act else "right_not_open_to_close")
    rep.append(dict(ep=ep, sec=round(sec, 1), keep=not why, why=",".join(why), chassis=round(chassis, 3)))
keep = [r for r in rep if r["keep"]]; drop = [r for r in rep if not r["keep"]]
from collections import Counter
out = dict(total=len(rep), keep=len(keep), drop=len(drop), keep_sec=round(sum(r["sec"] for r in keep), 1),
           keep_frames=int(round(sum(r["sec"] for r in keep) * 45)), drop_reasons=dict(Counter(r["why"] for r in drop)),
           keep_len_median=float(np.median([r["sec"] for r in keep])) if keep else 0,
           keep_with_chassis=sum(r["chassis"] > 0.02 for r in keep), drop_indices=[r["ep"] for r in drop])
json.dump(dict(summary=out, episodes=rep), open(d + ".clean.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False))
