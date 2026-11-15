"""Find the usable episodes in a 4-step grasp dataset (reach -> descend -> close -> lift/move, no placing).
Usage: python classify_v2.py <dataset_dir>  -> <dataset_dir>.clean.json (same shape as classify.py: summary.drop_indices)
An episode is kept only if ALL hold:
  time     4 s <= length <= 60 s
  hand     exactly one gripper is used (right OR left): it starts open, ends closed, closes exactly once; the other gripper is idle
  reach    the right hand travels >= 8 cm before the gripper closes (there is a real approach)
  descend  the hand goes down >= 4 cm on the way to the grasp
  move     after closing: >= 1.0 s more, and the hand rises >= 4 cm (or travels >= 8 cm) while staying closed
  chassis  no chassis command
Also reported, not used for dropping: share of time standing still (hesitation)."""
import sys, glob, json
import numpy as np, pandas as pd
from collections import Counter

d = sys.argv[1].rstrip("/"); FPS = 45
rows, shut = [], []
eps = []
for f in sorted(glob.glob(d + "/data/chunk-*/episode_*.parquet")):
    df = pd.read_parquet(f, columns=["action", "observation.state"])
    a = np.stack(df["action"].to_numpy()); s = np.stack(df["observation.state"].to_numpy())
    eps.append((int(f[-14:-8]), a, s))
# finger position when shut: learn "empty" vs "holding" from the data itself (two clusters of the end position)
endpos = np.array([s[-10:, 15].mean() for _, a, s in eps if a[-1, 47] < -1.0]) if eps else np.array([])
HANDS = {"right": dict(g=47, pos=15, ee=slice(55, 58)), "left": dict(g=39, pos=7, ee=slice(48, 51))}
for ep, a, s in eps:
    n = len(a); sec = n / FPS; why = []
    act = {h: (a[:, c["g"]].max() - a[:, c["g"]].min()) > 0.3 for h, c in HANDS.items()}
    hand = "right" if act["right"] and not act["left"] else ("left" if act["left"] and not act["right"] else None)
    if hand is None:
        why.append("两只手都动了夹爪" if act["right"] and act["left"] else "两只手的夹爪都没动")
        hand_c = HANDS["right"]
    else:
        hand_c = HANDS[hand]
    g = a[:, hand_c["g"]]
    closed = g < -0.5; trans = int(((~closed[:-1]) & closed[1:]).sum()); opens = int((closed[:-1] & (~closed[1:])).sum())
    r_ok = g[0] > 1.0 and g[-1] < -1.0
    ee = s[:, hand_c["ee"]]; step = np.linalg.norm(np.diff(ee, axis=0), axis=1)
    tc = int(np.argmax(closed)) if closed.any() else n - 1
    reach = float(step[:tc].sum()) if tc > 0 else 0.0
    descend = float(ee[0, 2] - ee[:tc + 1, 2].min()) if tc > 0 else 0.0
    post = (n - tc) / FPS; lift = float(ee[tc:, 2].max() - ee[tc, 2]); travel = float(step[tc:].sum()) if tc < n - 1 else 0.0
    still = float((step < 0.0004).mean()); chassis = float(np.abs(a[:, 73:76]).max()); fin = float(s[-10:, hand_c["pos"]].mean())
    other = "left" if hand == "right" else "right"
    other_move = float(np.linalg.norm(np.diff(s[:, HANDS[other]["ee"]], axis=0), axis=1).sum()) if hand else 0.0
    if sec < 4: why.append("太短")
    if sec > 60: why.append("太长")
    if hand and not r_ok: why.append("夹爪没有从张开到合上")
    elif hand and (trans != 1 or opens != 0): why.append(f"夹了{trans}次/松了{opens}次")
    if hand and r_ok and reach < 0.08: why.append("没有伸手过程")
    if hand and r_ok and descend < 0.04: why.append("没有下探")
    if hand and r_ok and (post < 1.0 or (lift < 0.04 and travel < 0.08)): why.append("夹住后没有移动")
    if chassis > 0.02: why.append("底盘动了")
    rows.append(dict(ep=ep, hand=hand or "?", sec=round(sec, 1), keep=not why, why="、".join(why), t_close=round(tc / FPS, 1), reach_cm=round(reach * 100, 1),
                     descend_cm=round(descend * 100, 1), after_close_s=round(post, 1), lift_cm=round(lift * 100, 1), move_cm=round(travel * 100, 1),
                     still_share=round(still, 2), finger_end=round(fin, 3), chassis=round(chassis, 3), other_arm_move_cm=round(other_move * 100, 1),
                     start_ee=[round(float(x), 3) for x in ee[0]], end_ee=[round(float(x), 3) for x in ee[-1]]))
keep = [r for r in rows if r["keep"]]; drop = [r for r in rows if not r["keep"]]
q = lambda k: [float(np.percentile([r[k] for r in keep], p)) for p in (5, 50, 95)] if keep else []
out = dict(total=len(rows), keep=len(keep), drop=len(drop), keep_sec=round(sum(r["sec"] for r in keep), 1),
           keep_frames=int(round(sum(r["sec"] for r in keep) * FPS)), drop_reasons=dict(Counter(r["why"] for r in drop)),
           keep_len_p5_50_95=q("sec"), reach_cm_p5_50_95=q("reach_cm"), descend_cm_p5_50_95=q("descend_cm"), lift_cm_p5_50_95=q("lift_cm"),
           after_close_s_p5_50_95=q("after_close_s"), still_share_median=float(np.median([r["still_share"] for r in keep])) if keep else 0,
           start_ee_std_cm=(np.std([r["start_ee"] for r in keep], axis=0) * 100).round(1).tolist() if keep else [],
           start_ee_median=np.median([r["start_ee"] for r in keep], axis=0).round(3).tolist() if keep else [],
           by_hand={h: dict(keep=sum(1 for r in keep if r["hand"] == h), sec=round(sum(r["sec"] for r in keep if r["hand"] == h), 1),
                            episodes=[r["ep"] for r in keep if r["hand"] == h]) for h in ("right", "left")},
           other_arm_move_cm_median=float(np.median([r["other_arm_move_cm"] for r in keep])) if keep else 0,
           drop_indices=[r["ep"] for r in drop])
json.dump(dict(summary=out, episodes=rows), open(d + ".clean.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
