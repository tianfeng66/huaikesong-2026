"""Dataset quality stats from LeRobot parquet. Usage: python ds_quality.py <dataset_dir>"""
import sys, glob, json
import numpy as np, pandas as pd
d = sys.argv[1]
rows = []
for f in sorted(glob.glob(d + "/data/chunk-*/episode_*.parquet")):
    df = pd.read_parquet(f, columns=["observation.state", "action"])
    s = np.stack(df["observation.state"].to_numpy()); a = np.stack(df["action"].to_numpy())
    n = len(s)
    la, lg, ra, rg = a[:, 0:7], a[:, 7], a[:, 8:15], a[:, 15]
    sl, sr = s[:, 0:7], s[:, 8:15]
    vel = np.abs(np.diff(sr, axis=0)).sum(1) * 45  # rad/s summed over joints, right arm
    velL = np.abs(np.diff(sl, axis=0)).sum(1) * 45
    chassis = np.abs(a[:, 73:76]).max() if a.shape[1] >= 76 else 0
    rows.append(dict(ep=int(f[-14:-8]), sec=round(n / 45, 1),
        r_move=round(float(np.abs(sr[-1] - sr[0]).sum()), 2), l_move=round(float(np.abs(sl[-1] - sl[0]).sum()), 2),
        r_idle=round(float((vel < 0.05).mean()), 2),
        rg0=round(float(rg[0]), 2), rg1=round(float(rg[-1]), 2), rg_rng=round(float(rg.max() - rg.min()), 2),
        lg_rng=round(float(lg.max() - lg.min()), 2), chassis=round(float(chassis), 3),
        r_start=sr[0].round(2).tolist()))
df = pd.DataFrame(rows)
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200)
print(df.drop(columns=["r_start"]).to_string(index=False))
st = np.array([r["r_start"] for r in rows])
print("\nSUMMARY", json.dumps(dict(
    episodes=len(df), total_sec=round(float(df.sec.sum()), 1), median_sec=float(df.sec.median()),
    right_arm_moves=int((df.r_move > 0.3).sum()), left_arm_moves=int((df.l_move > 0.3).sum()),
    right_gripper_acts=int((df.rg_rng > 0.2).sum()), left_gripper_acts=int((df.lg_rng > 0.2).sum()),
    chassis_moves=int((df.chassis > 0.02).sum()), idle_ratio_mean=round(float(df.r_idle.mean()), 2),
    right_start_pose_std_per_joint=st.std(0).round(2).tolist()), ensure_ascii=False))
