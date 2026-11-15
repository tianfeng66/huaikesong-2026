#!/usr/bin/env python3
"""Adam2.0 control panel for B70. Stdlib only. Wraps the `adam` launcher; one command at a time.
  python3 ui_server.py [port]      key is read from ./ui.key (sent by the page as X-Key)
Motion commands (replay / pose / run) only start when the request says a person is at the e-stop."""
import json, os, subprocess, sys, threading, time, signal, collections
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = open(os.path.join(HERE, "ui.key")).read().strip()
ADAM = "/root/adam-data/deploy/adam.sh"
TRIALS = os.path.join(HERE, "trials.jsonl")
NAVDIR = "/root/adam-data/deploy/outputs"


def jread(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return None
CMDS = {  # name -> (argv builder, moves robot?, label)
    "status": (lambda a: [ADAM, "status"], False, "查看状态"),
    "start": (lambda a: [ADAM, "start"], False, "启动客户端"),
    "stopclient": (lambda a: [ADAM, "stop"], False, "关闭客户端"),
    "check": (lambda a: [ADAM, "check"], False, "上机前检查"),
    "savedown": (lambda a: [ADAM, "savedown"], False, "记住放下位"),
    "link": (lambda a: [ADAM, "link"], False, "检查连接"),
    "teach": (lambda a: [ADAM, "teach"], False, "手柄记录桌前读数（按 X 记录，不动）"),
    "servo": (lambda a: [ADAM, "servo"], False, "视觉微调（预览，不动）"),
    "servoact": (lambda a: [ADAM, "servo", "act"], True, "视觉微调（真动）"),
    "watch": (lambda a: [ADAM, "watch", str(min(max(int(a or 20), 5), 120))], False, "看沙包（只看不动）"),
    "replay": (lambda a: [ADAM, "replay"], True, "回放昨晚动作"),
    "pose": (lambda a: [ADAM, "pose"] + ([a] if a in ("right", "left", "zero", "auto", "down") else []), True, "手臂到起始姿态"),
    "navwhere": (lambda a: [ADAM, "nav", "where"], False, "底盘：现在在哪"),
    "navreset": (lambda a: [ADAM, "nav", "reset", wp(a)], False, "底盘：设定当前位置"),
    "navplan": (lambda a: [ADAM, "nav", "plan", wp(a)], False, "底盘：预览路线"),
    "navspeed": (lambda a: [ADAM, "nav", "speed", {"1": "1", "1.5": "1.5", "2": "2"}[str(a)]], False, "底盘：速度倍数"),
    "navjog": (lambda a: [ADAM, "nav", "jog", jog(a)], True, "底盘：点动"),
    "navgo": (lambda a: [ADAM, "nav", "go", wp(a)], True, "底盘：开到点位"),
    "cruise": (lambda a: ["/usr/bin/python3", "/root/adam-data/ui/mission.py", "--act", "--no-grasp", "--loops", str(min(max(int(a or 1), 1), 5))], True, "总流程：底盘巡航（不含夹取）"),
    "fullrun": (lambda a: (lambda loops, hand: ["/usr/bin/env", "MISSION_HAND=" + (hand if hand in ("right", "left") else "right"), "/usr/bin/python3", "/root/adam-data/ui/mission.py", "--act", "--loops", str(min(max(int(loops or 1), 1), 5))])(*(str(a or "1").split(":") + ["right"])[:2]), True, "总流程：全流程（含夹取）"),
    "ticketrun": (lambda a: (lambda loops, hand: ["/usr/bin/env", "MISSION_HAND=" + (hand if hand in ("right", "left") else "right"), "/usr/bin/python3", "/root/adam-data/ui/mission.py", "--act", "--ticket", "--loops", str(min(max(int(loops or 1), 1), 5))])(*(str(a or "1").split(":") + ["right"])[:2]), True, "总流程：操作票模式（关键步骤逐步确认）"),
    "resume": (lambda a: (lambda step, hand: ["/usr/bin/env", "MISSION_HAND=" + (hand if hand in ("right", "left", "auto") else "right"), "/usr/bin/python3", "/root/adam-data/ui/mission.py", "--act", "--from", str(min(max(int(step or 13), 1), 20))])(*(str(a or "13").split(":") + ["right"])[:2]), True, "总流程：从指定步继续"),
    "holding": (lambda a: [ADAM, "holding", a if a in ("left", "right") else "right"], False, "检查夹爪持物"),
    "model": (lambda a: ["/root/adam-data/tools/switch_model.sh", {"v1": "adam_v1b_14508_pytorch", "v2": "adam_v2_5999_pytorch", "v3": "adam_v3_15999_pytorch"}[str(a)]], False, "切换后端模型"),
    "missionplan": (lambda a: ["/usr/bin/python3", "/root/adam-data/ui/mission.py"], False, "任务：预览步骤"),
    "run": (lambda a: (lambda sec, hand: [ADAM, "run", str(min(max(int(sec or 15), 5), 60))] + ([hand] if hand in ("right", "left", "auto") else []))(*(str(a or "15").split(":") + [""])[:2]), True, "模型抓取"),
}


def jog(a):
    r, f = [int(x) for x in str(a).split(",")]
    if not (abs(r) <= 20 and abs(f) <= 20 and (r == 0 or f == 0)):
        raise ValueError("bad jog")
    return f"{r},{f}"


def wp(a):
    a = str(a or "")
    if a not in ("P0", "P1", "P2", "P3", "P4", "P5"):
        raise ValueError("bad waypoint")
    return a


CALIB = os.path.join(HERE, "calib.json")
WPFILE = NAVDIR + "/nav/waypoints.json"


MARKS = NAVDIR + "/nav_marks.json"
VR_SEQ = ["P5", "P0", "P1", "P2", "P3", "P4", "P5"]   # origin on the yellow mark, then the captain's workflow order, closing back on yellow


def calib_load():
    c = jread(CALIB) or {"records": [], "checks": {}, "eyeball": {}, "notes": "", "applied": None}
    m = jread(MARKS)
    if m:
        marks = m.get("marks", []); seq = m.get("seq", VR_SEQ)
        c["vr"] = {"active": bool(m.get("active")), "marks": marks, "seq": seq, "next": seq[len(marks)] if len(marks) < len(seq) else None, "msg": m.get("last_msg", "")}
    return c


def calib_save(c):
    tmp = CALIB + ".tmp"; json.dump(c, open(tmp, "w", encoding="utf-8"), ensure_ascii=False); os.replace(tmp, CALIB)


def calib_op(body, who):
    """Calibration without a tape measure: the robot is parked on a floor mark by hand, we store what odometry reads there."""
    c = calib_load(); act = body.get("action")
    if act == "record":
        w = str(body.get("wp", ""))
        if w not in ("P0", "P1", "P2", "P3", "P4", "P5"):
            return 400, "点位不对"
        p = jread(NAVDIR + "/nav_pose.json")
        if not p or p.get("src") != "odom" or time.time() - p.get("epoch", 0) > 2 or (p.get("enc_age") is None or p["enc_age"] > 1):
            return 400, "位置程序没在运行或数据不新鲜：先在第 1 步启动客户端"
        if p.get("known") is False:
            return 400, "还没定原点：先把车停到黄区记号上，点「定原点」"
        if abs(p.get("speed_cm_s", 0)) > 1.5:
            return 400, "车还在动：停稳 3 秒再记录"
        c["records"].append({"wp": w, "right_cm": round(p["right_m"] * 100, 1), "forward_cm": round(p["forward_m"] * 100, 1),
                             "heading_deg": round(p["heading_rad"] * 57.2958, 1), "t": time.strftime("%H:%M:%S"), "who": who})
    elif act == "vr_start":
        json.dump({"active": True, "started": time.time(), "seq": VR_SEQ, "marks": [], "last_msg": ""}, open(MARKS, "w"), ensure_ascii=False)
        log(f"—— {who} 开始手柄标定：第一次按 X = 黄区原点 ——"); c.pop("vr", None); calib_save(c); return 200, "ok"
    elif act == "vr_stop":
        m = jread(MARKS) or {}
        marks = m.get("marks", [])
        if marks:
            c["records"] = [r for r in c["records"] if r.get("who") != "手柄X"] + marks[1:]     # marks[0] is the origin itself
        m["active"] = False; json.dump(m, open(MARKS, "w"), ensure_ascii=False); c.pop("vr", None)
        log(f"—— {who} 结束手柄标定：收下 {max(len(marks) - 1, 0)} 个点 ——")
    elif act == "undo":
        if c["records"]: c["records"].pop()
    elif act == "check":
        c["checks"][str(body.get("id"))[:20]] = bool(body.get("done"))
    elif act == "eyeball":
        c["eyeball"][str(body.get("id"))[:20]] = str(body.get("value"))[:20]
    elif act == "notes":
        c["notes"] = str(body.get("text", ""))[:1500]
    elif act == "clear":
        c = {"records": [], "checks": {}, "eyeball": {}, "notes": c.get("notes", ""), "applied": None}
    elif act == "apply":
        d = jread(WPFILE)
        if not d:
            return 500, "读不到点位文件"
        by = {}
        for r in c["records"]:
            by.setdefault(r["wp"], []).append(r)
        p5 = by.get("P5", [])
        if p5 and max(abs(p5[-1]["right_cm"]), abs(p5[-1]["forward_cm"])) > 20:
            return 400, "回到黄区时读数偏了 20 厘米以上，这次标定不可靠：回黄区重新定原点，再记一遍"
        changed = []
        for w, rs in by.items():
            if w == "P5":
                continue
            r = sum(x["right_cm"] for x in rs) / len(rs); f = sum(x["forward_cm"] for x in rs) / len(rs)
            old = d["waypoints"][w]; changed.append(f"{w}: ({old['right_cm']},{old['forward_cm']}) -> ({round(r)},{round(f)})")
            old.update(right_cm=round(r), forward_cm=round(f), note=f"真机标定 {time.strftime('%m-%d %H:%M')}（{len(rs)} 次记录取平均，{who}）")
        if not changed:
            return 400, "还没有可用的记录"
        try:
            import shutil; shutil.copy(WPFILE, WPFILE.replace(".json", time.strftime(".bak_%H%M%S.json")))
        except Exception:
            pass
        json.dump(d, open(WPFILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        c["applied"] = {"t": time.strftime("%H:%M:%S"), "who": who, "changed": changed}; log("—— 标定已应用：" + "；".join(changed) + " ——")
    else:
        return 400, "未知操作"
    c.pop("vr", None); calib_save(c); return 200, "ok"


lock = threading.Lock()
job = {"name": None, "label": None, "proc": None, "since": 0, "who": ""}
logbuf = collections.deque(maxlen=400)
history = collections.deque(maxlen=30)


def log(line):
    logbuf.append(time.strftime("%H:%M:%S ") + line.rstrip()[:300])


def pump(proc, name, label, who):
    for raw in iter(proc.stdout.readline, b""):
        log(raw.decode("utf-8", "replace"))
    rc = proc.wait()
    log(f"—— {label} 结束（返回码 {rc}）——")
    history.appendleft({"t": time.strftime("%H:%M:%S"), "cmd": label, "who": who, "rc": rc})
    with lock:
        job.update(name=None, label=None, proc=None, since=0, who="")


LAST_OP = {"who": "", "t": 0, "label": "", "ip": ""}


def start(name, arg, who, guarded):
    if name not in CMDS:
        return 400, "没有这个命令"
    build, moves, label = CMDS[name]
    if moves and not guarded:
        return 400, "会让机器人动的命令，必须先确认急停有人守着"
    with lock:
        if job["proc"] is not None:
            return 409, f"正在执行「{job['label']}」（{job['who']}），等它结束或先点停止"
        env = dict(os.environ, ADAM_YES="1")
        try:
            argv = build(arg)
        except Exception:
            return 400, "参数不对"
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        job.update(name=name, label=label, proc=proc, since=time.time(), who=who)
    log(f"—— {who} 开始：{label} {arg or ''} ——")
    if moves: LAST_OP.update(who=who, t=time.time(), label=label)
    threading.Thread(target=pump, args=(proc, name, label, who), daemon=True).start()
    return 200, "ok"


def halt(who):
    log(f"—— {who} 点了【停止】——")
    try:  # ask the programs inside the client container to stop cleanly (they send zero velocity first)
        subprocess.run([ADAM, "halt"], timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        log(f"halt: {e!r}")
    with lock:
        p = job["proc"]
    if p is not None:
        try:
            os.killpg(p.pid, signal.SIGINT)
        except Exception:
            pass
    return 200, "已发送停止"


# ---- voice control: text in (from any speech recogniser or the page), one confirmed command out ----
VOICE_INTENTS = [   # (keywords, command, arg, spoken name, moves?)
    (("全流程", "取沙包", "拿沙包", "取物", "开始任务", "执行任务", "去红区"), "fullrun", "1:right", "全流程取物", True),
    (("巡航", "走一圈", "底盘测试"), "cruise", "1", "底盘巡航", True),
    (("放下手臂", "手臂放下", "放下手", "收手"), "pose", "down", "手臂完全放下", True),
    (("抬手", "举手", "起始姿态", "准备姿态"), "pose", "right", "抬手到起始姿态", True),
    (("检查连接", "连接状态", "设备状态", "在线吗"), "link", None, "检查连接", False),
]
VOICE_STOP = ("停", "别动", "急停", "站住", "取消任务")
VOICE_YES = ("确认", "可以", "执行", "好的", "是的")
VOICE_NO = ("取消", "不要", "算了", "不执行")
KB = [   # (keywords, answer) - project knowledge Adam can talk about. Every number here comes from the repo docs.
    (("你是谁", "你叫什么", "自我介绍"), "我是 Adam，Adam2.0 队的机器人助手。你可以让我介绍项目，也可以让我指挥这台灵御 TA2 机器人去取沙包。"),
    (("能做什么", "会什么", "帮我做什么", "功能"), "我能做两类事。第一，介绍我们的项目，你可以问赛题、做法、模型、数据、导航、安全。第二，指挥机器人：取沙包、巡航、抬手、放下手臂、检查连接、停。会动的指令我会先复述，等你说确认。"),
    (("介绍", "项目", "讲一下", "讲讲"), "我们做的是危境取物。机器人从红区桌上的干扰物里抓起红色沙包，到黄区停十到十五秒模拟洗消，再送到绿区。我们的做法是上肢和底盘分开管：手臂交给视觉语言动作模型，底盘和流程交给程序。"),
    (("赛题", "任务是什么", "比赛", "红区", "黄区", "绿区"), "赛题叫危境取物，一共五关：识别定位、导航避障、抓取搬运、长程规划、人机交付。红区取沙包，黄区停十到十五秒，绿区放到桌上或者交到人手里。"),
    (("做法", "架构", "分工", "方案", "路线", "解耦"), "手臂的伸、抓、抬、放，由派零点五模型看着画面直接生成。底盘按提前标好的点位走。流程程序记住做到第几步，负责计时、重试和安全确认。这样分是因为相机没有深度，抓取只能从画面里学，而模型数不了秒。"),
    (("模型", "VLA", "派", "π", "pi0"), "我们用的是开源的派零点五视觉语言动作模型，在它的官方底座上用自己采的数据微调。动作是十九维，一次生成三十步。训练在云端四张 A100 上做，推理在本地的英特尔 B70 上跑。"),
    (("数据", "采集", "示范", "遥操作", "训练"), "数据全部是我们用 VR 遥操作采的。第一版四百五十三条，只用右手。第三版二百零七条，右手九十五条，左手一百一十二条，按找、下、夹、移四步筛过。"),
    (("版本", "V1", "V2", "V3", "几版"), "一共四个版本。派零点五官方底座。V1 只会右手。V2 左右手都会，按指令选手。V3 在 V2 基础上加了数据，并修掉了闲手被乱指挥的问题。三个版本都从同一个底座微调。"),
    (("左臂", "掉", "排障", "问题", "踩坑", "bug"), "真机上出现过右手抓、左臂往下掉。我们回数据里查，发现录右手时，闲着的左臂记录的指令和真实位置差了大约零点八弧度，模型把它学进去了。修法是数据里把闲手的指令改成真实位置重新训练，部署时让不抓的手保持原位。"),
    (("导航", "底盘", "里程计", "点位", "定位", "误差"), "底盘用三个全向轮，位置靠轮子里程计算。我们遥操作把关键点位走一遍，按手柄记录下来，机器人就按这些点位行驶。全程面朝墙，只平移不转身。到红区桌前，再用头部相机看沙包的位置做微调。"),
    (("安全", "急停", "确认", "保护"), "安全上有三层。会动的指令必须先确认，现场要有人守急停。速度有上限，看不到沙包或者数据断了就停车。说停，不需要确认，立即生效。"),
    (("算力", "B70", "推理", "延迟", "英特尔", "Intel"), "模型不装在机器人上。机器人只发画面、执行指令，模型在本地的英特尔 B70 显卡上推理，训练在云端完成。"),
    (("成功率", "效果", "准不准", "多少次"), "实话说，抓取成功率我们还没有做成规模的统计，结果以现场演示为准。"),
    (("团队", "队伍", "几个人", "谁做的"), "我们是 Adam2.0 队，一共六个人，来自怀客松二零二六旷维杯具身智能赛道。"),
]
VOICE_WAIT_S = 15

# ---- project wiki: every Markdown document of the repo cut into sections (src/kb/build_kb.py -> kb.json), plain retrieval, no LLM ----
import math, re as _re2
WIKI = {"docs": [], "sections": [], "idx": {}, "idf": {}}


def _grams(t):
    t = _re2.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", " ", str(t).lower()); out = []
    for w in t.split():
        if _re2.fullmatch(r"[0-9a-z.]+", w): out.append(w)
        else:
            for part in _re2.findall(r"[0-9a-z.]+|[\u4e00-\u9fff]+", w):
                out += [part] if part.isascii() else ([part[i:i + 2] for i in range(len(part) - 1)] or [part])
    return out


def wiki_load():
    d = jread(os.path.join(HERE, "kb.json")) or {"docs": [], "sections": []}
    idx = {}
    for s_ in d["sections"]:
        s_["_t"] = set(_grams(s_["title"] + " " + s_["doc_title"])); s_["_b"] = set(_grams(s_["text"]))
        for g in s_["_t"] | s_["_b"]: idx.setdefault(g, []).append(s_["id"])
    n = max(len(d["sections"]), 1)
    WIKI.update(docs=d["docs"], sections=d["sections"], idx=idx, idf={g: math.log(1 + n / len(v)) for g, v in idx.items()})


WIKI_STOP = set("什么 为什 怎么 么样 多少 多久 有没 没有 是什 今天 一下 可以 我们 你们 这个 那个 是不 不是 能不 吗 呢 的是 了吗 哪些 哪个 如何 请问 告诉 一下 介绍".split())
WIKI_WEIGHT = (("workshop_transcript_raw", 0.5), ("docs/usb/", 0.6), ("scripts/onboard", 0.6), ("literature_5tasks", 0.7), ("meeting_notes", 0.85),
               ("project_context", 1.25), ("model_versions", 1.25), ("poster_content", 1.2), ("edge_results", 1.2), ("CHANGELOG", 0.8))


def wiki_search(q, k=3):
    """Top sections for a question. Pieces of the question = 2-character grams; rare pieces weigh more, title hits count triple,
    pieces found nowhere pull the score down (so an off-topic question scores low)."""
    grams = [g for g in dict.fromkeys(_grams(q)) if g not in WIKI_STOP]
    qs = [g for g in grams if g in WIKI["idx"]]
    if not qs: return []
    top_idf = max(WIKI["idf"].values()); sc = {}
    for g in qs:
        for i in WIKI["idx"][g]:
            s_ = WIKI["sections"][i]; sc[i] = sc.get(i, 0) + WIKI["idf"][g] * (3 if g in s_["_t"] else 1)
    norm = (sum(WIKI["idf"][g] for g in qs) + top_idf * (len(grams) - len(qs))) * 2
    for i in sc:
        d = WIKI["sections"][i]["doc"]; sc[i] *= next((w for key, w in WIKI_WEIGHT if key in d), 1.0)
    top = sorted(sc.items(), key=lambda x: -x[1])[:k]
    return [dict(id=i, doc=WIKI["sections"][i]["doc"], title=WIKI["sections"][i]["title"], text=WIKI["sections"][i]["text"], score=round(min(v / norm, 1.0), 3)) for i, v in top]


def wiki_brief(text, q="", n=120):
    """The sentences of a section that match the question best, cleaned for speech."""
    t = _re2.sub(r"```.*?```", " ", text, flags=_re2.S)
    t = _re2.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t); t = _re2.sub(r"[`*#>]", "", t); t = _re2.sub(r"\|", "，", t)
    sents = [x.strip(" -，") for x in _re2.split(r"(?<=[。！？；])|\n+", t) if len(x.strip(" -，:：")) >= 8]
    if not sents: return _re2.sub(r"\s+", " ", t).strip()[:n]
    qg = set(_grams(q)) - WIKI_STOP
    best = max(range(len(sents)), key=lambda i: (len(qg & set(_grams(sents[i]))), -i))
    out = sents[best]
    if len(out) < 60 and best + 1 < len(sents): out += sents[best + 1]
    return _re2.sub(r"\s+", " ", out)[:n]


wiki_load()
_voice = {"pending": None, "t": 0, "log": collections.deque(maxlen=30)}


def ticket_answer(yes, who, choice=None):
    """Answer the question a running 操作票 mission is waiting on (mission.py polls this file)."""
    json.dump({"yes": bool(yes), "who": who, "choice": choice, "t": time.time()}, open(os.path.join(HERE, "confirm.json"), "w"), ensure_ascii=False)
    log(f"[操作票] {who}：{'确认' if yes else '不确认'}")
    return "已确认" if yes else "已拒绝"


def ticket_waiting():
    m = jread(os.path.join(HERE, "mission.json")) or {}
    return m.get("note") if m.get("status") == "等待确认" and time.time() - m.get("updated", 0) < 40 else None


def voice_say(text, status="voice"):
    """Reply goes to the page and to the same speech file the mission uses, so the TTS service reads it out."""
    _voice["log"].append({"at": time.strftime("%H:%M:%S"), "text": text, "status": status})
    try:
        with open(os.path.join(HERE, "mission_speech.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"seq": int(time.time() * 1000), "ts": time.time(), "at": time.strftime("%H:%M:%S"), "text": text, "step": None, "status": status}, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return text


def voice_op(text, who):
    """Stop is immediate. Anything that moves the robot is repeated back and only runs after a spoken/typed confirmation within 15 s."""
    t = str(text or "").strip().replace(" ", "")[:60]
    _voice["log"].append({"at": time.strftime("%H:%M:%S"), "text": t, "status": "heard"})
    log(f"[语音] {who}：{t}")
    import re as _re
    m = _re.match(r"^(嘿|嗨|你好|hi|hey)?[,，、 ]*(adam|亚当|阿当|艾登)[,，、。!！?？ ]*", t, _re.I)   # wake word: "Adam, 取沙包"
    if m and m.group(2):
        t = t[m.end():]
        if not t:
            return {"say": voice_say("我在。你可以让我介绍项目，或者指挥机器人。", "kb"), "action": "wake"}
    if not t:
        return {"say": "", "action": None}
    if any(k in t for k in VOICE_STOP) and not any(k in t for k in ("停留", "停多久")):
        _voice["pending"] = None; halt(who + "(语音)")
        return {"say": voice_say("已停止。", "stop"), "action": "stop"}
    if ticket_waiting():                                  # a 操作票 mission is asking: yes / no answers it
        if any(k in t for k in ("给我", "交给", "递给", "给你")):
            ticket_answer(True, who, "handover"); return {"say": "", "action": "ticket_handover"}
        if any(k in t for k in ("桌", "放下", "放那")):
            ticket_answer(True, who, "table"); return {"say": "", "action": "ticket_yes"}
        if any(k in t for k in VOICE_NO) or "不" in t:
            ticket_answer(False, who); return {"say": "", "action": "ticket_no"}
        if any(k in t for k in VOICE_YES):
            ticket_answer(True, who); return {"say": voice_say("收到。"), "action": "ticket_yes"}
    pend = _voice["pending"] if time.time() - _voice["t"] <= VOICE_WAIT_S else None
    if pend and any(k in t for k in VOICE_NO):
        _voice["pending"] = None
        return {"say": voice_say("已取消。"), "action": "cancel"}
    if pend and any(k in t for k in VOICE_YES):
        _voice["pending"] = None
        code, msg = start(pend[0], pend[1], who + "(语音)", True)
        return {"say": voice_say(f"开始执行{pend[2]}。" if code == 200 else f"没有执行：{msg}"), "action": pend[0] if code == 200 else None}
    if pend and pend[0] == "mode":
        strict = any(k in t for k in ("操作票", "严格", "安全", "逐步", "一步一步"))
        easy = any(k in t for k in ("展示", "纯享", "一口气", "直接", "连续"))
        if strict or easy:
            _voice["pending"] = None
            code, msg = start("ticketrun" if strict else "fullrun", "1:right", who + "(语音)", True)
            ok_say = "好，操作票模式。进红区前、夹住之后、清洗之后，我会各问你一次。现在出发。" if strict else "好，展示模式，一口气走完。现在出发。"
            return {"say": voice_say(ok_say if code == 200 else f"没有执行：{msg}"), "action": ("ticketrun" if strict else "fullrun") if code == 200 else None}
    for keys, cmd, arg, name, moves in VOICE_INTENTS:
        if any(k in t for k in keys):
            if not moves:
                code, msg = start(cmd, arg, who + "(语音)", False)
                return {"say": voice_say(f"正在{name}。" if code == 200 else f"没有执行：{msg}"), "action": cmd if code == 200 else None}
            q = quick()
            if not (q.get("robot") and q.get("data_age") is not None and q["data_age"] < 2):
                return {"say": voice_say("机器人没有连上，不能执行。请先检查连接。"), "action": None}
            if cmd == "fullrun":
                _voice["pending"] = ("mode", None, "取沙包：选择模式"); _voice["t"] = time.time()
                return {"say": voice_say("好的，去取沙包。请确认急停有人守着，然后告诉我：用操作票模式，还是展示模式？操作票模式每个关键步骤都先问你。", "ask"), "action": "ask", "pending": "取沙包：选择模式"}
            _voice["pending"] = (cmd, arg, name); _voice["t"] = time.time()
            return {"say": voice_say(f"将要执行{name}，机器人会运动。请确认急停有人守着，然后说确认。", "ask"), "action": "ask", "pending": name}
    if any(k in t for k in ("演示", "视频", "看看效果", "放电影", "放一下")):
        return {"say": voice_say("好，给你看两段真机演示，八倍速播放。左边是持物搬运，右边是空手出发、取物后搬运。", "kb"), "action": "video"}
    hits = wiki_search(t, 2)
    wiki_ans = lambda h: {"say": voice_say(f"我在项目资料里查到，{h['title'].split(' › ')[-1]}：{wiki_brief(h['text'], t)}", "kb"), "action": "wiki", "hits": [{k: x[k] for k in ("id", "doc", "title", "score")} for x in hits]}
    if hits and len(t) >= 6 and (hits[0]["score"] >= 0.45 or (hits[0]["score"] >= 0.28 and any(k in t for k in ("多少", "多久", "多大", "几", "哪天", "什么时候")))):        # a specific question the documents answer well beats the 14 canned answers
        return wiki_ans(hits[0])
    for keys, ans in KB:
        if any(k.lower() in t.lower() for k in keys):
            return {"say": voice_say(ans, "kb"), "action": "kb"}
    if hits and hits[0]["score"] >= 0.25:
        return wiki_ans(hits[0])
    return {"say": voice_say("这个我还不会。你可以问我项目的事，比如赛题、做法、模型、数据；也可以让我指挥机器人：取沙包、巡航、抬手、放下手臂、检查连接、停。"), "action": None}


_train = {"t": 0, "d": {}}
A100 = ["ssh", "-i", "/root/adam-data/.k/team_key", "-p", "20102", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new",
        "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "root@120.92.140.190"]
TRAIN_REMOTE = ("python3 -c \"import json,glob,os;d=max(glob.glob('/outputs/webui/runs/*/'),key=os.path.getmtime);"
                "m=[json.loads(l) for l in open(d+'metrics.jsonl')] if os.path.exists(d+'metrics.jsonl') else [];k=max(1,len(m)//300);"
                "print(json.dumps({'run':os.path.basename(d[:-1]),'status':json.load(open(d+'status.json')),'meta':json.load(open(d+'meta.json')),"
                "'curve':[[x['step'],x['loss']] for x in m[::k]]+([[m[-1]['step'],m[-1]['loss']]] if m else [])}))\"")


def train_state():
    """Read-only view of the newest training run on A100 (status + loss curve), cached 30 s. Never sends any control command."""
    if time.time() - _train["t"] > 30:
        try:
            d = json.loads(subprocess.run(A100 + [TRAIN_REMOTE], capture_output=True, text=True, timeout=25).stdout)
            st = d["status"]; left = max(st.get("total", 0) - st.get("step", 0), 0) * (st.get("s_per_step") or 1.67)
            d["eta_epoch"] = time.time() + left if st.get("state") == "running" else None; d["fetched"] = time.time(); _train["d"] = d
        except Exception as e:
            _train["d"] = dict(_train["d"], error=f"读不到 A100：{e}"[:120])
        _train["t"] = time.time()
    return _train["d"]


def quick():
    def sh(c):
        try:
            return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=4).stdout.strip()
        except Exception:
            return ""
    return {"server": bool(sh("ss -ltn | grep ':8000 '")), "client": "Up" in sh("docker ps --filter name=^adam-client$ --format '{{.Status}}'"),
            "video": bool(sh("ss -uln | grep ':8890 '")), "load": sh("cut -d' ' -f1 /proc/loadavg"),
            "robot": bool(sh("ping -c1 -W1 192.168.31.27 >/dev/null 2>&1 && echo up")), "data_age": data_age(),
            "watch": sh("tail -n 1 /root/adam-data/deploy/outputs/watch.log")[:120]}


def data_age():
    """Seconds since the robot last sent wheel data (None = never / unknown). This is the real 'is the robot talking to us' signal."""
    p = jread(NAVDIR + "/nav_pose.json")
    if not p or p.get("src") != "odom":
        return None
    if time.time() - p.get("epoch", 0) > 3 or p.get("enc_age") is None:
        return 9999
    return round(float(p["enc_age"]), 1)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def authed(self):
        return self.headers.get("X-Key", "") == KEY

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self.send(200, open(os.path.join(HERE, "index.html"), "rb").read(), "text/html; charset=utf-8")
        if self.path.startswith("/media/") and self.path.split("/")[-1] in ("demo01_8x.mp4", "demo02_8x.mp4", "demo01.jpg", "demo02.jpg"):
            f = self.path.split("/")[-1]
            return self.send(200, open(os.path.join(HERE, "media", f), "rb").read(), "video/mp4" if f.endswith("mp4") else "image/jpeg")
        if self.path.startswith("/wiki"):
            return self.send(200, open(os.path.join(HERE, "wiki.html"), "rb").read(), "text/html; charset=utf-8")
        if self.path.startswith("/assistant"):
            return self.send(200, open(os.path.join(HERE, "assistant.html"), "rb").read(), "text/html; charset=utf-8")
        if not self.authed():
            return self.send(401, {"error": "口令不对"})
        if self.path.startswith("/api/tts"):             # Adam's voice = the Breeze voice deployed on this machine; cached per sentence
            from urllib.parse import urlparse, parse_qs
            import hashlib
            text = (parse_qs(urlparse(self.path).query).get("text") or [""])[0][:200]
            cdir = os.path.join(HERE, "tts_cache"); os.makedirs(cdir, exist_ok=True)
            f = os.path.join(cdir, hashlib.sha1(text.encode()).hexdigest() + ".wav")
            if not os.path.exists(f):
                with lock:
                    busy = job["proc"] is not None
                if busy or not text:                     # never synthesise while the robot is working: the grasp model needs the GPU
                    return self.send(204, b"", "audio/wav")
                try:
                    r = subprocess.run(["/usr/bin/python3", os.path.join(HERE, "voice_worker.py"), "tts", text], capture_output=True, timeout=40)
                    if r.returncode != 0 or len(r.stdout) < 2000: return self.send(204, b"", "audio/wav")
                    open(f, "wb").write(r.stdout)
                except Exception:
                    return self.send(204, b"", "audio/wav")
            return self.send(200, open(f, "rb").read(), "audio/wav")
        if self.path.startswith("/api/kb"):
            from urllib.parse import urlparse, parse_qs
            qd = parse_qs(urlparse(self.path).query); q = (qd.get("q") or [""])[0]; doc = (qd.get("doc") or [""])[0]
            if doc:
                return self.send(200, {"doc": doc, "sections": [{k: s_[k] for k in ("id", "title", "text")} for s_ in WIKI["sections"] if s_["doc"] == doc]})
            if q:
                return self.send(200, {"q": q, "hits": wiki_search(q, min(int((qd.get("k") or ["5"])[0]), 10))})
            return self.send(200, {"docs": WIKI["docs"], "sections": len(WIKI["sections"])})
        if self.path.startswith("/api/floor"):
            try:
                return self.send(200, open(os.path.join(HERE, "floor.jpg"), "rb").read(), "image/jpeg")
            except Exception:
                return self.send(404, {"error": "no floor image"})
        if self.path.startswith("/api/map"):
            return self.send(200, jread(NAVDIR + "/nav/waypoints.json") or {})
        if self.path.startswith("/api/train"):
            return self.send(200, train_state())
        if self.path.startswith("/api/pose"):
            return self.send(200, {"pose": jread(NAVDIR + "/nav_pose.json"), "now": time.time()})
        if self.path.startswith("/api/state"):
            with lock:
                j = {"name": job["name"], "label": job["label"], "who": job["who"], "sec": int(time.time() - job["since"]) if job["since"] else 0}
            trials = []
            if os.path.exists(TRIALS):
                trials = [json.loads(l) for l in open(TRIALS, encoding="utf-8").read().splitlines()[-30:] if l.strip()]
            speech = []
            speech_file = os.path.join(HERE, "mission_speech.jsonl")
            if os.path.exists(speech_file):
                try:
                    for raw_line in open(speech_file, encoding="utf-8").read().splitlines()[-20:]:
                        if raw_line.strip():
                            speech.append(json.loads(raw_line))
                except Exception:
                    speech = []
            return self.send(200, {"job": j, "log": list(logbuf)[-120:], "history": list(history), "quick": quick(), "model": (open("/root/adam-data/infer/current_model.txt").read().strip() if os.path.exists("/root/adam-data/infer/current_model.txt") else "?"), "trials": trials, "pose": jread(NAVDIR + "/nav_pose.json"), "now": time.time(), "mission": jread(os.path.join(HERE, "mission.json")), "speech": speech, "last_op": dict(LAST_OP, ago=int(time.time() - LAST_OP["t"]) if LAST_OP["t"] else None), "me_ip": self.client_address[0], "ticket": ticket_waiting(), "voice": list(_voice["log"])[-12:], "pending": (_voice["pending"][2] if _voice["pending"] and time.time() - _voice["t"] <= VOICE_WAIT_S else None), "calib": calib_load(), "waypoints": (jread(WPFILE) or {}).get("waypoints", {}),
                                   "cmds": {k: {"label": v[2], "moves": v[1]} for k, v in CMDS.items()}})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.authed():
            return self.send(401, {"error": "口令不对"})
        if self.path == "/api/asr":                      # raw 16 kHz mono wav in -> recognised text out (models on this machine)
            raw = self.rfile.read(min(int(self.headers.get("Content-Length", 0) or 0), 4_000_000))
            try:
                r = subprocess.run(["/usr/bin/python3", os.path.join(HERE, "voice_worker.py"), "asr"], input=raw, capture_output=True, timeout=25)
                text = r.stdout.decode("utf-8", "ignore").strip().splitlines()[-1] if r.stdout.strip() else ""
                return self.send(200, {"ok": bool(text), "text": text, "err": "" if text else r.stderr.decode("utf-8", "ignore")[-200:]})
            except Exception as e:
                return self.send(200, {"ok": False, "text": "", "err": repr(e)[:200]})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or b"{}")
        except Exception:
            return self.send(400, {"error": "bad json"})
        who = str(body.get("who", ""))[:12] or "匿名"
        if self.path == "/api/run":
            code, msg = start(str(body.get("cmd")), body.get("arg"), who, bool(body.get("guarded")))
            if code == 200 and CMDS[str(body.get("cmd"))][1]: LAST_OP["ip"] = self.client_address[0]
            return self.send(code, {"ok": code == 200, "msg": msg})
        if self.path == "/api/confirm":
            return self.send(200, {"ok": True, "msg": ticket_answer(bool(body.get("yes")), who, body.get("choice"))})
        if self.path == "/api/voice":
            return self.send(200, dict(voice_op(body.get("text"), who), ok=True, history=list(_voice["log"])[-8:]))
        if self.path == "/api/stop":
            code, msg = halt(who)
            return self.send(code, {"ok": True, "msg": msg})
        if self.path == "/api/calib":
            code, msg = calib_op(body, who)
            return self.send(code, {"ok": code == 200, "msg": msg})
        if self.path == "/api/trial":
            rec = {k: str(body.get(k, ""))[:80] for k in ("pos", "reach", "close", "lift", "smooth", "note")}
            rec.update(t=time.strftime("%m-%d %H:%M:%S"), who=who)
            with open(TRIALS, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return self.send(200, {"ok": True})
        self.send(404, {"error": "not found"})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18790
    log("控制面板启动")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
