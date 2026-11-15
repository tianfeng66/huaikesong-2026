import numpy as np, pandas as pd, glob, json
F=sorted(glob.glob("/ds/data/chunk-000/*.parquet")); S=[];E=[];G=[]
for f in F:
    d=pd.read_parquet(f,columns=["observation.state"]); s=np.stack(d["observation.state"].values)
    S.append(s[0]); E.append(s[-1]); g=np.where(s[:,47]<0)[0]; G.append(s[g[0]] if len(g) else s[-1])
S=np.array(S);E=np.array(E);G=np.array(G); np.set_printoptions(precision=2,suppress=True,linewidth=200)
for name,A in (("start",S),("at_grasp",G),("end",E)):
    r=A[:,8:15]; print(name,"R arm median",np.median(r,0)); print("   p5 ",np.percentile(r,5,0)); print("   p95",np.percentile(r,95,0)); print("   std",r.std(0))
    print("   R ee xyz median",np.median(A[:,55:58],0),"std",A[:,55:58].std(0), "| L arm std",A[:,0:7].std(0).round(2))
print("L arm start median",np.median(S[:,0:7],0)); print("L ee",np.median(S[:,48:51],0))
m=np.median(S[:,8:15],0); d=np.abs(S[:,8:15]-m).max(1); print("start: max joint dev from median  p50/p90/max",np.percentile(d,[50,90,100]).round(2))
# nearest real episode to the median start pose
i=int(np.argmin(np.abs(S[:,8:15]-m).sum(1))); print("episode closest to median start:",i)
json.dump({"right_start_median":m.tolist(),"left_start_median":np.median(S[:,0:7],0).tolist(),"right_p5":np.percentile(S[:,8:15],5,0).tolist(),"right_p95":np.percentile(S[:,8:15],95,0).tolist(),"closest_episode":i},open("/out/start_pose.json","w"),indent=1)
