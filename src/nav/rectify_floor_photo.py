"""Top-down floor map from one phone photo, using the 1 m x 1 m yellow tape square as the ruler.
Usage: python rectify.py <photo> <out_prefix>"""
import sys, json, cv2, numpy as np
img = cv2.imread(sys.argv[1]); out = sys.argv[2]; H, W = img.shape[:2]
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
yel = cv2.inRange(hsv, (18, 70, 120), (36, 255, 255))
yel[: int(H * 0.55)] = 0                                     # floor only (the lamp stand is yellow too)
yel = cv2.morphologyEx(yel, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
cnts, _ = cv2.findContours(yel, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
c = max(cnts, key=cv2.contourArea); hull = cv2.convexHull(c)
quad = None
for eps in np.linspace(0.01, 0.08, 15):
    ap = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True)
    if len(ap) == 4: quad = ap.reshape(4, 2).astype(np.float32); break
print("yellow contour area", cv2.contourArea(c), "quad", None if quad is None else quad.tolist())
if quad is None: sys.exit("could not find 4 corners")
s = quad.sum(1); d = quad[:, 0] - quad[:, 1]
far_l, near_r = quad[np.argmin(s)], quad[np.argmax(s)]; far_r, near_l = quad[np.argmax(d)], quad[np.argmin(d)]
PPM = 160                                                     # pixels per metre in the map
ox, oy = 3.3 * PPM, 3.2 * PPM                                 # where the yellow square's far-left corner lands
dst = np.float32([[ox, oy], [ox + PPM, oy], [ox + PPM, oy + PPM], [ox, oy + PPM]])
M = cv2.getPerspectiveTransform(np.float32([far_l, far_r, near_r, near_l]), dst)
top = cv2.warpPerspective(img, M, (int(7.6 * PPM), int(5.2 * PPM)))
cv2.imwrite(out + "_top.jpg", top, [cv2.IMWRITE_JPEG_QUALITY, 88])
th = cv2.cvtColor(top, cv2.COLOR_BGR2HSV)
def lines(mask, name):
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    ys, xs = np.where(mask > 0)
    if len(xs) < 200: print(name, "not found"); return None
    box = [float((xs.min() - ox) / PPM), float((xs.max() - ox) / PPM), float((oy - ys.max()) / PPM), float((oy - ys.min()) / PPM)]
    print(name, "extent in metres: right %.2f..%.2f  forward(towards wall) %.2f..%.2f" % tuple(box)); return box
res = {"ppm": PPM, "origin_px": [ox, oy], "yellow_quad_px": quad.tolist(),
       "red": lines(cv2.inRange(th, (0, 120, 110), (7, 255, 255)) | cv2.inRange(th, (173, 120, 110), (180, 255, 255)), "red tape"),
       "green": lines(cv2.inRange(th, (55, 90, 60), (88, 255, 255)), "green tape"),
       "yellow": lines(cv2.inRange(th, (18, 70, 120), (36, 255, 255)), "yellow tape"),
       "blue_cloth": lines(cv2.inRange(th, (100, 120, 60), (125, 255, 255)), "blue cloth")}
json.dump(res, open(out + ".json", "w"), indent=1)
