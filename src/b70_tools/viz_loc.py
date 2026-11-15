import sys, av, cv2, numpy as np, pandas as pd
sys.path.insert(0, "/ws"); from sandbag_locator import locate
d = pd.read_csv("/out/loc_eval/locator_eval.csv"); ok = d[d.stereo]
tiles = []
for e in (154, 300, 440, 30):
    with av.open(f"/ds/videos/chunk-000/observation.images.head_camera/episode_{e:06d}.mp4") as c:
        f = next(c.decode(video=0)).to_ndarray(format="rgb24")
    w = f.shape[1] // 2; h = f.shape[0]; img = cv2.cvtColor(f[:, :w], cv2.COLOR_RGB2BGR).copy(); r = locate(f)
    img = cv2.resize(img, (w * 2, h * 2)); W, H = w * 2, h * 2
    for u, v in zip(ok.u, ok.v): cv2.circle(img, (int(u * W), int(v * H)), 2, (0, 255, 255), -1)
    u0, u1, v0, v1 = ok.u.quantile(.03), ok.u.quantile(.97), ok.v.quantile(.03), ok.v.quantile(.97)
    cv2.rectangle(img, (int(u0 * W), int(v0 * H)), (int(u1 * W), int(v1 * H)), (0, 255, 255), 2)
    if r["left"]:
        x, y, bw, bh = [2 * k for k in r["left"]["box"]]; cv2.rectangle(img, (x, y), (x + bw, y + bh), (0, 255, 0), 3)
        inside = u0 <= r["u"] <= u1 and v0 <= r["v"] <= v1
        cv2.putText(img, "IN WORKSPACE" if inside else "OUT", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (0, 255, 0) if inside else (0, 0, 255), 3)
    tiles.append(img)
cv2.imwrite("/out/loc_eval/overview.jpg", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]))
print(round(u0,3), round(u1,3), round(v0,3), round(v1,3))
