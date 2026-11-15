import numpy as np, pandas as pd, glob
J=list(range(0,7))+list(range(8,15)); rows=[]
for f in sorted(glob.glob("/ds/data/chunk-000/*.parquet")):
    d=pd.read_parquet(f,columns=["observation.state","action","task_index"]); rows.append((int(f[-14:-8]), int(d["task_index"].iloc[0]), np.stack(d["action"].values), np.stack(d["observation.state"].values)))
for name,t in (("right",0),("left",1)):
    R=[r for r in rows if r[1]==t]; S=np.array([r[3][0][J] for r in R]); med=np.median(S,0); i=int(np.argmin(np.abs(S-med).sum(1)))
    np.savez(f"/out/v2_start_{name}.npz", action=R[i][2], state=R[i][3], fps=45.0)
    print(name,"episodes",len(R),"picked ep",R[i][0],"max joint dev of picked from median",round(float(np.abs(S[i]-med).max()),2),"| spread p50/p90 of others",np.percentile(np.abs(S-med).max(1),[50,90]).round(2))
