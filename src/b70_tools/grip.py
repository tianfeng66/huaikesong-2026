import sys, glob, numpy as np, pandas as pd
d=sys.argv[1]; out=[]
for f in sorted(glob.glob(d+"/data/chunk-*/episode_*.parquet")):
    df=pd.read_parquet(f,columns=["observation.state","action"])
    s=np.stack(df["observation.state"].to_numpy()); a=np.stack(df["action"].to_numpy())
    out.append([s[:,7].max()-s[:,7].min(), s[:,15].max()-s[:,15].min(), a[:,39].max()-a[:,39].min(), a[:,47].max()-a[:,47].min(), a[0,47], a[-1,47], a[0,39], a[-1,39]])
o=np.array(out); np.set_printoptions(precision=2,suppress=True,linewidth=200)
print("cols: Lpos_rng Rpos_rng Leff_rng Reff_rng Reff_first Reff_last Leff_first Leff_last")
print(o[::4])
print("R gripper effort changes >0.3 in", int((o[:,3]>0.3).sum()), "eps; L in", int((o[:,2]>0.3).sum()))
print("R pos changes >0.05 in", int((o[:,1]>0.05).sum()), "; L in", int((o[:,0]>0.05).sum()))
print("R effort: start closed(neg)->?", np.round(np.median(o[:,4]),2), np.round(np.median(o[:,5]),2), " L:", np.round(np.median(o[:,6]),2), np.round(np.median(o[:,7]),2))
