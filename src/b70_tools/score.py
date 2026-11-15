"""Offline scoring: feed recorded frames to the converted policy, compare predicted 30-step chunk with the human actions.
NOTE: episodes come from the training set (no held-out data exists yet) -> this is a pipeline sanity check + fit measure."""
import dataclasses, json, sys, time, pathlib
import numpy as np, pandas as pd, av
from openpi.training import config as _config
from openpi.policies import policy_config

DS = pathlib.Path(sys.argv[1]); CK = sys.argv[2]; OUT = sys.argv[3]
NEP = int(sys.argv[4]) if len(sys.argv) > 4 else 40
FRACS = (0.1, 0.35, 0.6, 0.8); H = 30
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
info = json.load(open(DS / "meta/info.json")); task = json.loads(open(DS / "meta/tasks.jsonl").readline())["task"]
eps = np.linspace(0, info["total_episodes"] - 1, NEP).astype(int)
rows = []; lat = []
for e in eps:
    df = pd.read_parquet(DS / f"data/chunk-000/episode_{e:06d}.parquet")
    act = np.stack(df["action"].values); st = np.stack(df["observation.state"].values); n = len(df)
    ts = sorted({min(int(n * f), n - 2) for f in FRACS})
    vid = {k: frames(DS / f"videos/chunk-000/observation.images.{k}/episode_{e:06d}.mp4", ts) for k in ("head_camera", "left_color", "right_color")}
    for t in ts:
        obs = {"observation/state": st[t].astype(np.float64), "prompt": task,
               **{f"observation/images/{k}": vid[k][t] for k in vid}}
        t0 = time.time(); pred = np.asarray(policy.infer(obs)["actions"]); lat.append(time.time() - t0)
        gt = act[t:t + H][:, SEL]; m = len(gt); p = pred[:m]
        hold = np.tile(np.concatenate([st[t][0:7], [st[t][39]], st[t][8:15], [st[t][47]], [0, 0, 0]]), (m, 1))
        rows.append(dict(ep=int(e), t=int(t), n=int(n), m=m,
            r_arm=float(np.abs(p[:, 8:15] - gt[:, 8:15]).mean()), r_arm_hold=float(np.abs(hold[:, 8:15] - gt[:, 8:15]).mean()),
            l_arm=float(np.abs(p[:, 0:7] - gt[:, 0:7]).mean()), l_arm_hold=float(np.abs(hold[:, 0:7] - gt[:, 0:7]).mean()),
            r_arm_last=float(np.abs(p[-1, 8:15] - gt[-1, 8:15]).mean()), r_move=float(np.abs(gt[-1, 8:15] - st[t][8:15]).mean()),
            r_pred_move=float(np.abs(p[-1, 8:15] - st[t][8:15]).mean()),
            rg_mae=float(np.abs(p[:, 15] - gt[:, 15]).mean()), rg_sign=float(((p[:, 15] < 0) == (gt[:, 15] < 0)).mean()),
            rg_gt_closed=float((gt[:, 15] < 0).mean()), rg_pred_closed=float((p[:, 15] < 0).mean()),
            lg_sign=float(((p[:, 7] < 0) == (gt[:, 7] < 0)).mean()), chassis=float(np.abs(p[:, 16:19]).max())))
        print(rows[-1], flush=True)
d = pd.DataFrame(rows); d.to_csv(OUT + ".csv", index=False)
s = {k: float(d[k].mean()) for k in d.columns if k not in ("ep", "t", "n", "m")}
s.update(samples=len(d), episodes=int(len(eps)), latency_med_ms=float(np.median(lat[2:]) * 1000),
         by_frac={str(f): {k: float(g[k].mean()) for k in ("r_arm", "r_arm_hold", "rg_sign", "rg_gt_closed", "rg_pred_closed")}
                  for f, g in d.groupby(pd.cut(d.t / d.n, [0, .2, .45, .7, 1.0]).astype(str))})
json.dump(s, open(OUT + ".json", "w"), indent=1); print("SUMMARY", json.dumps(s, indent=1))
