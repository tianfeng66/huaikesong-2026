"""Offline check of sandbag_locator on a LeRobot dataset: detection rate at frame 0 of every episode,
where the sandbag sits in the image, and whether the pixel position predicts where the hand grasped."""
import sys, json, glob, pathlib
import av, cv2, numpy as np, pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from sandbag_locator import locate, draw

DS, OUT = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
rows = []
files = sorted(glob.glob(str(DS / "data/chunk-000/*.parquet")))
for f in files:
    e = int(f[-14:-8])
    s = np.stack(pd.read_parquet(f, columns=["observation.state"])["observation.state"].values)
    g = np.where(s[:, 47] < 0)[0]; sg = s[g[0]] if len(g) else s[-1]
    with av.open(str(DS / f"videos/chunk-000/observation.images.head_camera/episode_{e:06d}.mp4")) as c:
        frame = next(c.decode(video=0)).to_ndarray(format="rgb24")
    r = locate(frame)
    rows.append(dict(ep=e, found=r["found"], stereo=r["stereo"], u=r["u"], v=r["v"], area=r["area"], disp=r["disparity"],
                     gx=float(sg[55]), gy=float(sg[56]), gz=float(sg[57]), sx=float(s[0][55]), sy=float(s[0][56])))
    if e % 30 == 0 or not r["found"]:
        cv2.imwrite(str(OUT / f"{'ok' if r['found'] else 'MISS'}_ep{e:03d}.jpg"), cv2.cvtColor(draw(frame, r), cv2.COLOR_RGB2BGR))
d = pd.DataFrame(rows); d.to_csv(OUT / "locator_eval.csv", index=False)
ok = d[d.found]
summ = dict(episodes=len(d), found=int(d.found.sum()), rate=float(d.found.mean()), stereo_ok=int(d.stereo.sum()), stereo_rate=float(d.stereo.mean()),
            u=[float(ok.u.quantile(q)) for q in (.05, .5, .95)], v=[float(ok.v.quantile(q)) for q in (.05, .5, .95)],
            disp=[float(ok.disp.quantile(q)) for q in (.05, .5, .95)], area=[float(ok.area.quantile(q)) for q in (.05, .5, .95)])
# does (u, v, disparity) predict where the right hand closed (arm-base frame, metres)?
k = ok.dropna(subset=["disp"])
A = np.c_[k.u, k.v, k.disp, np.ones(len(k))]
for name in ("gx", "gy"):
    coef, *_ = np.linalg.lstsq(A, k[name].values, rcond=None); res = k[name].values - A @ coef
    summ[f"fit_{name}"] = dict(r2=float(1 - res.var() / k[name].values.var()), resid_cm=float(np.abs(res).mean() * 100), spread_cm=float(k[name].std() * 100))
json.dump(summ, open(OUT / "locator_eval.json", "w"), indent=1); print(json.dumps(summ, indent=1))
