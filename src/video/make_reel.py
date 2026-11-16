"""Demo reel: two real clips (8x) cut into stages, with the route strip, captions and Adam's narration.  python3 make_reel.py"""
import subprocess, os, wave
from PIL import Image, ImageDraw, ImageFont
V = os.path.dirname(os.path.abspath(__file__)); R = "/Users/minilyu/Documents/Claude_Mini_agent/huaikesong-2026"
FF = "/private/tmp/claude-501/-Users-minilyu/82fc4e29-a3ec-4d59-a6ef-ec377ce32d9c/scratchpad/qrv/lib/python3.14/site-packages/imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v9.0"
W, H = 1920, 1080; INK = (21, 23, 26); BG = (246, 246, 244); MUT = (107, 111, 118); ZR = (215, 48, 31); ZY = (242, 194, 0); ZG = (26, 150, 72)
hei = lambda s: ImageFont.truetype("/System/Library/Fonts/STHeiti Medium.ttc", s); lite = lambda s: ImageFont.truetype("/System/Library/Fonts/STHeiti Light.ttc", s)
din = lambda s: ImageFont.truetype("/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf", s)
PH = [("出发", ZG), ("进红区", ZR), ("抓取", ZR), ("带离", ZR), ("洗消", ZY), ("放下", ZG)]
VX, VW = 1180, 612        # the portrait clip sits on the right, full height


def base(zone):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    for x in range(0, W, 160): d.line([(x, 0), (x, H)], fill=(233, 233, 230))
    for y in range(0, H, 150): d.line([(0, y), (W, y)], fill=(233, 233, 230))
    d.rectangle([0, 0, 34, H], fill=zone); return im, d


def track(d, cur, y=860):
    x0, x1 = 130, 1060; n = len(PH); step = (x1 - x0) / (n - 1)
    for k in range(n - 1): d.rectangle([x0 + k * step, y - 6, x0 + (k + 1) * step, y + 6], fill=PH[k][1] if k < cur else (207, 209, 212))
    for k, (name, col) in enumerate(PH):
        cx = x0 + k * step; r = 26 if k == cur else 17
        d.ellipse([cx - r, y - r, cx + r, y + r], fill=INK if k == cur else (col if k < cur else BG), outline=INK if k >= cur else col, width=4)
        if k == cur: d.text((cx, y), str(k + 1), font=din(28), fill="white", anchor="mm")
        d.text((cx, y + 62), name, font=hei(30 if k == cur else 26), fill=INK if k <= cur else MUT, anchor="mm")


def stage(i, title, lines, cur, zone, note="8 倍速 · 真机实拍 · 动作未剪辑"):
    im, d = base(zone)
    d.text((130, 120), f"环节 {i}", font=hei(36), fill=MUT); d.text((126, 180), title, font=hei(104), fill=INK)
    y = 350
    for ln in lines: d.text((130, y), ln, font=lite(46), fill=(38, 41, 46)); y += 76
    track(d, cur); d.text((130, 1000), note, font=lite(28), fill=MUT)
    d.rectangle([VX, 0, VX + VW, H], fill=(0, 0, 0)); p = f"{V}/bg{i}.png"; im.save(p); return p


def card(name, big, small, zone, extra=None):
    im, d = base(zone); d.text((130, 330), big, font=hei(128), fill=INK); y = 520
    for ln in small: d.text((134, y), ln, font=lite(50), fill=(38, 41, 46)); y += 84
    if extra: d.text((134, 960), extra, font=lite(30), fill=MUT)
    ph = Image.open(f"{R}/src/ui/media/p_hero.jpg"); ph = ph.resize((VW, int(ph.height * VW / ph.width))); im.paste(ph.crop((0, 0, VW, H)) if ph.height >= H else ph, (VX, 0))
    p = f"{V}/{name}.png"; im.save(p); return p


def dur(f):
    w = wave.open(f); return w.getnframes() / w.getframerate()


def run(a): subprocess.run([FF, "-loglevel", "error", "-y"] + a, check=True)


AUD = ["-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "128k"]; VID = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30"]
def still(img, wav, out, pad=0.9):
    t = dur(wav) + pad + 0.5
    run(["-loop", "1", "-t", f"{t}", "-i", img, "-i", wav, "-filter_complex", f"[1:a]adelay=500|500,apad[a]", "-map", "0:v", "-map", "[a]", "-t", f"{t}"] + VID + AUD + [out])


def clip(bg, src, ss, t, wav, out):
    # crop the "8x" badge row off the top, scale to full height, put it in the black slot
    run(["-loop", "1", "-t", f"{t}", "-i", bg, "-ss", f"{ss}", "-t", f"{t}", "-i", src, "-i", wav, "-filter_complex",
         f"[1:v]crop=544:890:0:70,scale=-2:{H},crop={VW}:{H}[v];[0:v][v]overlay={VX}:0[o];[2:a]adelay=400|400,apad[a]", "-map", "[o]", "-map", "[a]", "-t", f"{t}"] + VID + AUD + [out])


D1, D2 = f"{R}/site/media/demo01_8x.mp4", f"{R}/site/media/demo02_8x.mp4"; N = lambda k: f"{V}/n/n{k}.wav"; parts = []
still(card("c0", "危境取物", ["真机演示", "灵御 TA2 · π0.5 模型 · Intel B70 本地推理"], ZG, "Adam2.0 · 怀客松 2026「旷维杯」具身智能赛道"), N(0), f"{V}/p0.mp4"); parts.append("p0.mp4")
clip(stage(1, "出发，进红区", ["空手出发", "底盘按程序标好的点位行驶", "开到红区桌前"], 1, ZR), D2, 0, 9, N(1), f"{V}/p1.mp4"); parts.append("p1.mp4")
clip(stage(2, "抓取", ["模型看着相机画面", "从水瓶中间抓起红色沙包", "程序确认夹住了才走"], 2, ZR), D2, 9, 9.5, N(2), f"{V}/p2.mp4"); parts.append("p2.mp4")
clip(stage(3, "带离红区", ["夹着沙包后退、平移", "限速行驶，手臂保持不动"], 3, ZR), D2, 18.5, 9, N(3), f"{V}/p3.mp4"); parts.append("p3.mp4")
clip(stage(4, "持物搬运", ["沿着地面的区域线移动", "全程没有掉落", "之后在黄区停 12 秒洗消，到绿区放下"], 4, ZY), D1, 4, 14, N(4), f"{V}/p4.mp4"); parts.append("p4.mp4")
still(card("c5", "接下来", ["请看现场演示", "有问题可以直接问 Adam"], ZG, "两段实拍为分开拍摄，各为连续镜头；抓取成功率尚无成规模统计"), N(5), f"{V}/p5.mp4", pad=1.6); parts.append("p5.mp4")
open(f"{V}/list.txt", "w").write("".join(f"file '{V}/{p}'\n" for p in parts))
run(["-f", "concat", "-safe", "0", "-i", f"{V}/list.txt", "-c", "copy", "-movflags", "+faststart", f"{V}/demo_reel.mp4"])
run(["-ss", "8", "-i", f"{V}/demo_reel.mp4", "-frames:v", "1", "-q:v", "3", f"{V}/demo_reel.jpg"])
print("done", os.path.getsize(f"{V}/demo_reel.mp4") // 1024, "KB")
