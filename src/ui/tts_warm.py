#!/usr/bin/env python3
"""Pre-generate Adam's voice for every fixed sentence, so the same voice also plays while the robot is working
(the panel never synthesises during a job; cached sentences are served from ui/tts_cache).  Run on B70:  python3 tts_warm.py"""
import json, os, time, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); KEY = open(os.path.join(HERE, "ui.key")).read().strip()
FIXED = """收到指令，前往红区取物|本轮任务完成|已到黄区，开始停留12秒。|前面是红区。是否确认进入？|已经夹住沙包。是否确认带回？|清洗完成。放到桌面，还是交给你？
没有确认，自动返回起点。|没有确认。我把沙包放回原处，清洗后返回。|交到手里的动作还没有训练好，这次我先放到桌面。|没有回答，我按默认放到桌面。|好，放到桌面。
已回到起点。沙包留在红区原处。|任务已中断并停止。|收到，开始底盘巡航。|没有抓稳，准备第1次重抓。|没有抓稳，准备第2次重抓。|收到。|已停止。|已取消。
我在。你可以让我介绍项目，或者指挥机器人。|好，操作票模式。进红区前、夹住之后、清洗之后，我会各问你一次。现在出发。|好，展示模式，一口气走完。现在出发。
好的，去取沙包。请确认急停有人守着，然后告诉我：用操作票模式，还是展示模式？操作票模式每个关键步骤都先问你。
我在等你回答：前面是红区。是否确认进入？请说确认，或者说取消。|我在等你回答：已经夹住沙包。是否确认带回？请说确认，或者说取消。|我在等你回答：清洗完成。放到桌面，还是交给你？请说放到桌面，或者说交给我。
机器人没有连上，不能执行。请先检查连接。|好，给你看两段真机演示，八倍速播放。左边是持物搬运，右边是空手出发、取物后搬运。
这个问题我答不好，请问问我的队友。我能讲的有：任务是什么、解决什么问题、技术方案、创新点、模型、数据、导航、安全、测试结果、不足和下一步。
这个话题我知道的就是这些。你可以换个角度问，比如创新点、不足、下一步。|将要执行抬手到起始姿态，机器人会运动。请确认急停有人守着，然后说确认。|将要执行手臂完全放下，机器人会运动。请确认急停有人守着，然后说确认。|将要执行底盘巡航，机器人会运动。请确认急停有人守着，然后说确认。
开始执行抬手到起始姿态。|开始执行手臂完全放下。|开始执行底盘巡航。|正在检查连接。""".replace("\n", "|").split("|")
faq = json.load(open(os.path.join(HERE, "faq.json")))
import re
SLIDES = re.findall(r'data-say="([^"]+)"', open(os.path.join(HERE, "slides.html"), encoding="utf-8").read()) if os.path.exists(os.path.join(HERE, "slides.html")) else []
texts = [t for t in dict.fromkeys(SLIDES + FIXED + [e["a"] for e in faq] + [e["more"] for e in faq if e.get("more")]) if t]
todo, done = list(texts), 0
for rnd in range(40):
    left = []
    for t in todo:
        try:
            r = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18790/api/tts?text=" + urllib.parse.quote(t[:200]), headers={"X-Key": KEY}), timeout=60)
            if r.status == 200 and len(r.read()) > 2000: done += 1; continue
        except Exception:
            pass
        left.append(t)
    print(time.strftime("%H:%M:%S"), f"round {rnd + 1}: ready {done}/{len(texts)}, left {len(left)}", flush=True)
    todo = left
    if not todo: break
    time.sleep(30)          # a job was running (or the voice server was busy): try the rest later
