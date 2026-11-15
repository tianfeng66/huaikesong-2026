import numpy as np, pandas as pd, glob, json
rows=[]
for f in sorted(glob.glob("/ds/data/chunk-000/*.parquet")):
    d=pd.read_parquet(f,columns=["observation.state","action","task_index"]); s=np.stack(d["observation.state"].values); a=np.stack(d["action"].values)
    rows.append((int(f[-14:-8]), int(d["task_index"].iloc[0]), s[0], a, s))
np.set_printoptions(precision=2,suppress=True,linewidth=220)
S=np.array([r[2] for r in rows]); t=np.array([r[1] for r in rows])
for name,m in (("right-hand eps",t==0),("left-hand eps",t==1),("all",t>=0)):
    print(name,m.sum()); print("  R arm start median",np.median(S[m][:,8:15],0),"std",S[m][:,8:15].std(0)); print("  L arm start median",np.median(S[m][:,0:7],0),"std",S[m][:,0:7].std(0))
med=np.median(S[:,list(range(0,7))+list(range(8,15))],0); d=np.abs(S[:,list(range(0,7))+list(range(8,15))]-med).sum(1); i=int(np.argmin(d))
print("closest episode to the all-episode median start:",rows[i][0],"task",rows[i][1],"dev sum",round(float(d[i]),2),"| per-episode max joint dev p50/p90",np.percentile(np.abs(S[:,list(range(0,7))+list(range(8,15))]-med).max(1),[50,90]).round(2))
np.savez("/out/v2_start.npz", action=rows[i][3], state=rows[i][4], fps=45.0)
print("v1 start R",[-0.156,-0.816,0.300,-1.595,-0.737,-0.490,-0.520],"L",[0.506,1.304,-0.433,1.008,0.916,-0.539,0.700])
