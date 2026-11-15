import sys, json, av, numpy as np
sys.path.insert(0, "/ws"); from sandbag_locator import locate
rows = {"right": [], "left": []}
for l in open("/ds/meta/episodes.jsonl"):
    e = json.loads(l); hand = "left" if "left" in e["tasks"][0] else "right"
    with av.open(f"/ds/videos/chunk-000/observation.images.head_camera/episode_{e['episode_index']:06d}.mp4") as c:
        f = next(c.decode(video=0)).to_ndarray(format="rgb24")
    r = locate(f)
    if r["found"]: rows[hand].append((r["u"], r["v"]))
for h, v in rows.items():
    a = np.array(v); print(h, len(a), "u q05/50/95", np.round(np.quantile(a[:, 0], [.05, .5, .95]), 3).tolist(), "min/max", round(a[:, 0].min(), 3), round(a[:, 0].max(), 3), "v med", round(float(np.median(a[:, 1])), 3))
R, L = np.array(rows["right"])[:, 0], np.array(rows["left"])[:, 0]
best = max(np.linspace(0.2, 0.8, 121), key=lambda t: (R > t).mean() + (L <= t).mean())
print("best split u", round(float(best), 3), "right ok", round(float((R > best).mean()), 3), "left ok", round(float((L <= best).mean()), 3))
