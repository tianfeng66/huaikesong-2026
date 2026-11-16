"""Offline check of the "idle arm" problem: on recorded frames, how far does the model command the arm that is NOT grasping
away from where it actually is?  (rad, over the 30-step chunk).  Also the grasping arm's error against the human action.
  score_idle.py <dataset> <checkpoint> <out.json> [episodes per hand=15] [prompt override: v1 uses "Pick up the red sandbag."]
NOTE: frames come from the v3 training set -> a fit measure, not a success rate."""
import dataclasses, json, sys, time, pathlib
import numpy as np, pandas as pd, av
from openpi.training import config as _config
from openpi.policies import policy_config

DS = pathlib.Path(sys.argv[1]); CK = sys.argv[2]; OUT = sys.argv[3]
NEP = int(sys.argv[4]) if len(sys.argv) > 4 else 15
PROMPT = sys.argv[5] if len(sys.argv) > 5 else None
FRACS = (0.15, 0.45, 0.75); H = 30
SEL = list(range(0, 7)) + [39] + list(range(8, 15)) + [47] + [73, 74, 75]

def frames(path, idxs):
    want, out = set(idxs), {}
    with av.open(str(path)) as c:
        for i, f in enumerate(c.decode(video=0)):
            if i in want: out[i] = f.to_ndarray(format="rgb24")
            if i >= max(want): break
    return out

cfg = _config.get_config("pi05_teleavatar_v2_chassis")
cfg = dataclasses.replace(cfg, model=dataclasses.replace(cfg.model, pytorch_compile_mode=None))
policy = policy_config.create_trained_policy(cfg, CK, pytorch_device="xpu")
E = [json.loads(l) for l in open(DS / "meta/episodes.jsonl")]
by = {"right": [e for e in E if "right hand" in e["tasks"][0]], "left": [e for e in E if "left hand" in e["tasks"][0]]}
rows = []
for hand, lst in by.items():
    for e in [lst[i] for i in np.linspace(0, len(lst) - 1, min(NEP, len(lst))).astype(int)]:
        k = e["episode_index"]; df = pd.read_parquet(DS / f"data/chunk-000/episode_{k:06d}.parquet")
        act = np.stack(df["action"].values); st = np.stack(df["observation.state"].values); n = len(df)
        ts = sorted({min(int(n * f), n - 2) for f in FRACS})
        vid = {c: frames(DS / f"videos/chunk-000/observation.images.{c}/episode_{k:06d}.mp4", ts) for c in ("head_camera", "left_color", "right_color")}
        for t in ts:
            obs = {"observation/state": st[t].astype(np.float64), "prompt": PROMPT or e["tasks"][0], **{f"observation/images/{c}": vid[c][t] for c in vid}}
            p = np.asarray(policy.infer(obs)["actions"]); gt = act[t:t + H][:, SEL]; m = len(gt); p = p[:m]
            L, R = slice(0, 7), slice(8, 15); idle, work = (L, R) if hand == "right" else (R, L)
            now = np.concatenate([st[t][0:7], [0], st[t][8:15]])
            rows.append(dict(hand=hand, ep=k, t=t, idle_mean=float(np.abs(p[:, idle] - now[idle]).mean()), idle_max=float(np.abs(p[:, idle] - now[idle]).max()),
                             idle_end=float(np.abs(p[-1, idle] - now[idle]).max()), work_err=float(np.abs(p[:, work] - gt[:, work]).mean()),
                             work_hold=float(np.abs(now[work] - gt[:, work]).mean())))
            print(rows[-1], flush=True)
d = pd.DataFrame(rows)
s = {h: {c: float(g[c].mean()) for c in ("idle_mean", "idle_max", "idle_end", "work_err", "work_hold")} | {"idle_max_worst": float(g.idle_max.max()), "samples": int(len(g))} for h, g in d.groupby("hand")}
json.dump(s, open(OUT, "w"), indent=1); print("SUMMARY", json.dumps(s, indent=1))
