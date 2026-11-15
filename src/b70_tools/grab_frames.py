import av, sys, cv2, pandas as pd, numpy as np
DS="/ds"; eps=[int(x) for x in sys.argv[1].split(",")]
for e in eps:
    s=np.stack(pd.read_parquet(f"{DS}/data/chunk-000/episode_{e:06d}.parquet",columns=["observation.state"])["observation.state"].values)
    g=np.where(s[:,47]<0)[0]; tg=int(g[0]) if len(g) else len(s)-1
    for k in ("head_camera","right_color","left_color"):
        with av.open(f"{DS}/videos/chunk-000/observation.images.{k}/episode_{e:06d}.mp4") as c:
            for i,f in enumerate(c.decode(video=0)):
                if i in (0,tg):
                    tag = "start" if i==0 else "grasp"
                    cv2.imwrite(f"/out/ep{e:03d}_{k}_{tag}.jpg", cv2.cvtColor(f.to_ndarray(format="rgb24"),cv2.COLOR_RGB2BGR))
                if i>=tg: break
