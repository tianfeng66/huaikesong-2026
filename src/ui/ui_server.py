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
    "selfcheck": (lambda a: ["/usr/bin/python3", "/root/adam-data/ui/selfcheck.py"], False, "开场自检（不动机器人）"),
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
    (("自检", "开场检查", "检查一下系统", "系统检查", "体检"), "selfcheck", None, "开场自检", False),
    (("检查连接", "连接状态", "设备状态", "在线吗"), "link", None, "检查连接", False),
]
VOICE_STOP = ("停", "别动", "急停", "站住", "取消任务")
VOICE_YES = ("确认", "可以", "执行", "好的", "是的")
VOICE_NO = ("取消", "不要", "算了", "不执行")
FAQ = []    # spoken answers about the project: faq.json = [{"k": [keywords], "a": answer, "more": follow-up}]. Edit that file to teach Adam.


def faq_load():
    global FAQ
    FAQ = jread(os.path.join(HERE, "faq.json")) or []


def faq_best(t):
    """Best entry = largest total length of matched keywords (a long, specific keyword beats a short generic one)."""
    tl = t.lower(); best, bs = None, 0
    for e in FAQ:
        sc = sum(len(k) for k in e["k"] if k.lower() in tl)
        if sc > bs: best, bs = e, sc
    return best, bs


VOICE_MORE = ("还有呢", "还有吗", "继续", "详细", "展开", "具体", "多讲", "再讲", "然后呢", "多说", "再说")
T_YES = ("确认", "可以", "执行", "带回", "带走", "进去", "进入", "好", "是", "行", "进", "带", "继续", "嗯", "对", "没问题", "同意", "ok", "OK", "走")
T_NO = ("不进", "不带", "不确认", "不要", "不行", "不用", "不可以", "不同意", "不去", "不拿", "取消", "算了", "别", "放回", "返回", "回去", "否定", "拒绝")


def cn_num(t):
    """第十一步 / 第11步 / 跳到第 7 步 -> 11 / 11 / 7 (0 when there is no number)."""
    import re
    m = re.search(r"第?(\d{1,2})步", t)
    if m: return int(m.group(1))
    m = re.search(r"第([一二两三四五六七八九十]{1,3})步", t)
    if not m: return 0
    d = dict(zip("一二两三四五六七八九", (1, 2, 2, 3, 4, 5, 6, 7, 8, 9))); w = m.group(1)
    if "十" not in w: return d.get(w, 0)
    a_, _, b_ = w.partition("十"); return (d.get(a_, 1) if a_ else 1) * 10 + (d.get(b_, 0) if b_ else 0)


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


wiki_load(); faq_load()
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
    # "停" inside a long question ("黄区要停几秒？") is a question, not a stop order. A stop is: an explicit stop phrase, or a very short utterance with 停.
    if any(k in t for k in ("停下", "停止", "急停", "别动", "站住", "停车", "快停", "停一下", "停停", "取消任务", "不要动")) or (len(t) <= 4 and "停" in t and not any(k in t for k in ("停留", "停多久", "停几"))):
        _voice["pending"] = None; halt(who + "(语音)")
        return {"say": voice_say("已停止。", "stop"), "action": "stop"}
    tq = ticket_waiting()
    if tq:                                                # a 操作票 mission is asking: whatever is said now is an answer to that question, never small talk
        is_q3 = "桌面" in tq
        if is_q3 and any(k in t for k in ("给我", "交给", "递给", "给你", "手里", "手上")):
            ticket_answer(True, who, "handover"); return {"say": "", "action": "ticket_handover"}
        if is_q3 and any(k in t for k in ("桌", "放下", "放那", "放着", "默认")):
            ticket_answer(True, who, "table"); return {"say": "", "action": "ticket_yes"}
        if any(k in t for k in T_NO) or (len(t) <= 4 and ("不" in t or "否" in t)):
            ticket_answer(False, who); return {"say": "", "action": "ticket_no"}
        asking = any(k in t for k in ("什么", "怎么", "多少", "哪", "谁"))          # a question is not a yes
        if not asking and (any(k in t for k in T_YES if len(k) > 1) or (len(t) <= 6 and any(k in t for k in T_YES))):
            ticket_answer(True, who); return {"say": voice_say("收到。"), "action": "ticket_yes"}
        return {"say": voice_say(f"我在等你回答：{tq}" + ("请说放到桌面，或者说交给我。" if is_q3 else "请说确认，或者说取消。"), "ask"), "action": "ask", "pending": tq}
    with lock:
        running = job["proc"] is not None
    ms = jread(os.path.join(HERE, "mission.json")) or {}
    steps = ms.get("steps") or []; cur = int(ms.get("current") or 0)
    title = lambda n: steps[n - 1]["title"].replace("：", "，") if 0 < n <= len(steps) else ""
    if any(k in t for k in ("哪一步", "第几步", "到哪了", "到哪儿了", "在干什么", "在做什么", "在干嘛", "进度", "任务状态", "下一步是", "下一步做", "还有几步", "做到哪")) and steps:
        if running and cur:
            nxt = f"下一步是{title(cur + 1)}。" if cur < len(steps) else "这是最后一步。"
            return {"say": voice_say(f"现在是第{cur}步，一共{len(steps)}步：{title(cur)}。{nxt}", "kb"), "action": "status"}
        if cur:
            return {"say": voice_say(f"现在没有任务在跑。上一次任务的结果是{ms.get('status') or '未知'}，停在第{cur}步：{title(cur)}。" + ("要接着走，可以说从这一步继续。" if ms.get("status") not in ("完成", "已返回") else ""), "kb"), "action": "status"}
    if any(k in t for k in ("继续任务", "接着走", "接着做", "从这一步继续", "从这步继续", "重试这一步", "再试一次", "跳到第", "从第", "继续执行")) and steps:
        n = cn_num(t) or (cur if ms.get("status") not in ("完成", "已返回") else 0)
        if running:
            return {"say": voice_say(f"任务还在进行，现在是第{cur}步。要换步骤，请先说停。"), "action": None}
        if not (1 <= n <= len(steps)):
            return {"say": voice_say(f"请告诉我从第几步继续，比如：从第十一步继续。一共{len(steps)}步。"), "action": None}
        _voice["pending"] = ("resume", f"{n}:right", f"从第{n}步继续"); _voice["t"] = time.time()
        return {"say": voice_say(f"将从第{n}步继续：{title(n)}。机器人会运动，之后一口气走完，不再提问。请确认急停有人守着，然后说确认。", "ask"), "action": "ask", "pending": f"从第{n}步继续"}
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
            if running:
                return {"say": voice_say(f"任务正在进行，现在是第{cur}步：{title(cur)}。要停下请说停。" if cur else "机器人正在执行别的动作，等它结束，或者说停。"), "action": None}
            q = quick()
            if not (q.get("robot") and q.get("data_age") is not None and q["data_age"] < 2):
                return {"say": voice_say("机器人没有连上，不能执行。请先检查连接。"), "action": None}
            if cmd == "fullrun":
                _voice["pending"] = ("mode", None, "取沙包：选择模式"); _voice["t"] = time.time()
                return {"say": voice_say("好的，去取沙包。请确认急停有人守着，然后告诉我：用操作票模式，还是展示模式？操作票模式每个关键步骤都先问你。", "ask"), "action": "ask", "pending": "取沙包：选择模式"}
            _voice["pending"] = (cmd, arg, name); _voice["t"] = time.time()
            return {"say": voice_say(f"将要执行{name}，机器人会运动。请确认急停有人守着，然后说确认。", "ask"), "action": "ask", "pending": name}
    if any(k in t for k in ("讲解", "汇报", "技术报告", "路演", "幻灯", "ppt", "PPT", "讲一遍", "开始介绍")) and not running:
        return {"say": "", "action": "slides"}             # the Adam page opens the slide deck and Adam narrates it
    if any(k in t for k in ("演示", "视频", "看看效果", "放电影", "放一下")):
        return {"say": "", "action": "video"}             # the Adam page opens the narrated demo reel full screen; no spoken reply, the reel has its own narration
    faq_load()
    hits = wiki_search(t, 2)
    wiki_ans = lambda h: {"say": voice_say(f"资料里是这样写的：{wiki_brief(h['text'], t, 170)}", "kb"), "action": "wiki", "hits": [{k: x[k] for k in ("id", "doc", "title", "score")} for x in hits]}
    e, sc = faq_best(t)
    last = _voice.get("last")
    if last and sc < 3 and any(k in t for k in VOICE_MORE):          # "还有呢 / 详细一点" continues the last topic
        _voice["last"] = None
        return {"say": voice_say(last.get("more") or "这个话题我知道的就是这些。你可以换个角度问，比如创新点、不足、下一步。", "kb"), "action": "kb"}
    if hits and len(t) >= 6 and sc < 4 and hits[0]["score"] >= 0.6:  # a specific question the documents answer well and the FAQ barely touches
        return wiki_ans(hits[0])
    if e and sc >= 2:
        _voice["last"] = e
        return {"say": voice_say(e["a"], "kb"), "action": "kb"}
    if hits and len(t) >= 6 and hits[0]["score"] >= 0.4:
        return wiki_ans(hits[0])
    return {"say": voice_say("这个问题我答不好，请问问我的队友。我能讲的有：任务是什么、解决什么问题、技术方案、创新点、模型、数据、导航、安全、测试结果、不足和下一步。"), "action": None}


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
        if self.path.startswith("/media/"):               # files of ui/media only (plain names, no sub-paths)
            import re as _rm
            f = self.path.split("?")[0].split("/")[-1]
            if _rm.fullmatch(r"[A-Za-z0-9_.-]{1,60}\.(mp4|jpg|png|svg)", f) and os.path.exists(os.path.join(HERE, "media", f)):
                return self.send(200, open(os.path.join(HERE, "media", f), "rb").read(), {"mp4": "video/mp4", "jpg": "image/jpeg", "png": "image/png", "svg": "image/svg+xml"}[f.rsplit(".", 1)[1]])
            return self.send(404, {"error": "not found"})
        if self.path.startswith("/slides"):
            return self.send(200, open(os.path.join(HERE, "slides.html"), "rb").read(), "text/html; charset=utf-8")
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
