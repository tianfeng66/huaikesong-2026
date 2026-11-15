#!/usr/bin/env python3
"""Mission sequencer for 危境取物 (tasks 2-5): runs the existing skills in order and records which step it is on.
Runs on the B70 host. Each skill is one `adam ...` command; nothing here talks to the robot directly.

  mission.py                  dry run: print the plan, run nothing
  mission.py --act            run it for real (a person with the e-stop must stand by)
  mission.py --act --pause    run, but wait for Enter before every step that moves the robot
  mission.py --act --from 6   resume from step 6
  mission.py --only 8         run a single step
  mission.py --act --pause --no-grasp   chassis cruise only (no sandbag check, no grasp, no delivery)

State for the control panel is written to MISSION_STATE (default /root/adam-data/ui/mission.json).
A step fails when its command exits non-zero or its expected text is missing: the mission stops there
(the robot holds still once commands stop) and can be resumed with --from.
"""
import argparse, json, os, subprocess, sys, time

ADAM = os.environ.get("ADAM", "/root/adam-data/deploy/adam.sh")
STATE = os.environ.get("MISSION_STATE", "/root/adam-data/ui/mission.json")
SPEECH_FILE = os.environ.get("MISSION_SPEECH_FILE", os.path.join(os.path.dirname(STATE), "mission_speech.jsonl"))
_speech_seq = 0
YELLOW_HOLD_S = 12            # rule: 10-15 s in the yellow zone on the way back
GRASP_S = 30

# (title, command or None, moves the robot?, text that must appear in the output or None, time limit s)
HAND = os.environ.get("MISSION_HAND", "right")      # which hand grasps: right | left
STEPS = [   # one full cycle. Soft steps (5th field) only warn when they fail.
    ("播报：收到指令", ["say", "收到指令，前往红区取物"], False, None, 10),
    ("检查：机器人在 P0 起点附近", [ADAM, "nav", "near", "P0"], False, "NEAR", 15),
    ("手臂：在起点抬到起始姿态", [ADAM, "pose", HAND], True, None, 40),
    ("底盘：P0 → P1 抬手极限位", [ADAM, "nav", "go", "P1"], True, "ARRIVED", 60),
    ("底盘：P1 → P2 绿区工作位", [ADAM, "nav", "go", "P2"], True, "ARRIVED", 60),
    ("底盘：P2 → P3 平移到红区工作位", [ADAM, "nav", "go", "P3"], True, "ARRIVED", 120),
    ("微调：看沙包把车挪进工作区", [ADAM, "servo", "act"], True, "IN WORKSPACE", 40, "soft"),   # visual servo, max 3 cm/s, max 20 s; soft: a miss only warns
    ("识别：确认沙包在工作区", [ADAM, "watch", "6"], False, "on target", 40, "soft"),
    ("抓取：VLA 模型", [ADAM, "run", str(GRASP_S), HAND], True, "Episode completed", GRASP_S + 60),
    ("确认：手里夹着东西", [ADAM, "holding", HAND], False, "HOLDING", 15),
    ("底盘：P3 → P4 后退到红区远位", [ADAM, "nav", "go", "P4"], True, "ARRIVED", 60),
    ("底盘：P4 → P5 平移到黄区", [ADAM, "nav", "go", "P5"], True, "ARRIVED", 90),
    (f"黄区洗消：停留 {YELLOW_HOLD_S} 秒", ["hold", str(YELLOW_HOLD_S)], False, None, YELLOW_HOLD_S + 5),
    ("底盘：P5 → P1 回到绿区一侧", [ADAM, "nav", "go", "P1"], True, "ARRIVED", 90),
    ("底盘：P1 → P2 绿区工作位", [ADAM, "nav", "go", "P2"], True, "ARRIVED", 60),
    ("放下：张开夹爪（未实测）", [ADAM, "release", HAND], True, "RELEASED", 15),
    ("底盘：P2 → P1 后退", [ADAM, "nav", "go", "P1"], True, "ARRIVED", 60),
    ("底盘：P1 → P0 回起点", [ADAM, "nav", "go", "P0"], True, "ARRIVED", 60),
    ("手臂：回到起点后完全放下", [ADAM, "pose", "down"], True, None, 40, "soft"),   # arms rest low, so nothing drops if power is cut; soft: skipped until a down pose is saved
    ("播报：本轮完成", ["say", "本轮任务完成"], False, None, 10),
]


MEMORY = os.environ.get("MISSION_MEMORY", os.path.join(os.path.dirname(STATE), "memory.json"))
RETRY = {"确认：手里夹着东西": ("底盘：退出到红区远位*", 2), "识别：确认沙包在工作区": (None, 0)}   # failed step -> (plan, max extra attempts)
REGRASP = ["底盘：P3 → P4 后退到红区远位", "手臂：在起点抬到起始姿态", "底盘：P2 → P3 平移到红区工作位", "微调：看沙包把车挪进工作区", "识别：确认沙包在工作区", "抓取：VLA 模型", "确认：手里夹着东西"]
SKIP_NO_GRASP = ("识别", "抓取", "确认：手里", "放下", "手臂")
mem = {"events": [], "sandbag_last_seen": None, "holding": None, "grasp_attempts": 0, "pose_at": None}


def remember(kind, **kw):
    """Experience memory: what happened, when. Object memory: where the sandbag was last seen, whether we hold it."""
    mem["events"].append(dict(t=time.strftime("%H:%M:%S"), kind=kind, **kw)); del mem["events"][:-60]
    try:
        tmp = MEMORY + ".tmp"; json.dump(mem, open(tmp, "w"), ensure_ascii=False); os.replace(tmp, MEMORY)
    except Exception:
        pass


def digest(title, out):
    """Pull facts out of a skill's output into memory."""
    import re
    if "沙包" in title:
        m = re.findall(r"sandbag=u=([0-9.]+) v=([0-9.]+)", out)
        if m: mem["sandbag_last_seen"] = dict(u=float(m[-1][0]), v=float(m[-1][1]), t=time.strftime("%H:%M:%S"), on_target="on target" in out)
    if "夹着" in title: mem["holding"] = "HOLDING" in out and "NOT HOLDING" not in out
    if "抓取" in title: mem["grasp_attempts"] += 1


def save(i, status, note="", started=None):
    d = {"steps": [{"n": k + 1, "title": s[0], "moves": s[2]} for k, s in enumerate(STEPS)], "current": i + 1 if i is not None else 0,
         "status": status, "note": note[-300:], "started": started, "updated": time.time(), "at": time.strftime("%H:%M:%S")}
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True); tmp = STATE + ".tmp"
        json.dump(d, open(tmp, "w"), ensure_ascii=False); os.replace(tmp, STATE)
    except Exception as e:
        print("state not saved:", e)


def emit_speech(text, step=None, status=""):
    """Append a structured speech event for the voice service without blocking mission execution."""
    global _speech_seq
    _speech_seq += 1
    payload = {
        "seq": _speech_seq,
        "ts": time.time(),
        "at": time.strftime("%H:%M:%S"),
        "text": str(text),
        "step": step,
        "status": status,
    }
    try:
        os.makedirs(os.path.dirname(SPEECH_FILE) or ".", exist_ok=True)
        with open(SPEECH_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ---- 操作票模式 (--ticket): ask before the key steps; no "yes" within the time limit -> go back to the start ----
# Three questions, each with its own answer to silence (captain's design, 2026-11-16):
#   1 before the red zone   : no / silence -> do not enter, go back to the start
#   2 after the grasp       : no / silence -> put the sandbag back where it is, still wash in the yellow zone, then go back to the start
#   3 after the yellow zone : "put it on the table" or silence -> table.  "give it to me" -> hand-over is not trained yet, so: table, and say so
TICKET = [
    {"before": "底盘：P2 → P3 平移到红区工作位", "q": "前面是红区。是否确认进入？", "on_no": "home"},
    {"before": "底盘：P3 → P4 后退到红区远位", "q": "已经夹住沙包。是否确认带回？", "on_no": "putdown"},
    {"before": "底盘：P5 → P1 回到绿区一侧", "q": "清洗完成。放到桌面，还是交给你？", "on_no": "table"},
]
CONFIRM = os.path.join(os.path.dirname(STATE), "confirm.json")
TICKET_WAIT_S = int(os.environ.get("TICKET_WAIT_S", "30"))


def ticket_question(title):
    return next((t for t in TICKET if title.startswith(t["before"])), None)


def wait_confirm(i, q, t0):
    """Returns ("yes" | "no" | "timeout", choice). choice is an optional word from the answer, e.g. "handover"."""
    try: os.remove(CONFIRM)
    except OSError: pass
    asked = time.time(); print(f"\n[操作票] {q}（{TICKET_WAIT_S} 秒内回答）", flush=True)
    emit_speech(q, step=i + 1, status="ask"); save(i, "等待确认", q, started=t0); remember("ticket_ask", n=i + 1, q=q)
    while time.time() - asked < TICKET_WAIT_S:
        time.sleep(0.3)
        try:
            d = json.load(open(CONFIRM))
        except Exception:
            continue
        if d.get("t", 0) >= asked - 1:
            ans = "yes" if d.get("yes") else "no"
            print(f"[操作票] 回答：{'确认' if ans == 'yes' else '不确认'} {d.get('choice') or ''}（{d.get('who', '')}）", flush=True)
            remember("ticket_answer", n=i + 1, yes=ans == "yes", choice=d.get("choice")); return ans, d.get("choice")
    print("[操作票] 超时没有回答", flush=True); remember("ticket_timeout", n=i + 1); return "timeout", None


def go_home(i, t0):
    """Refused / unanswered ticket: drive back to the start mark, lower the arms, end the mission."""
    emit_speech("没有确认，自动返回起点。", step=i + 1, status="return"); save(i, "自动返回", "操作票未确认，正在返回起点", started=t0)
    print("\n=== 操作票未确认：返回起点 ===", flush=True)
    for argv in ([ADAM, "nav", "go", "P0"], [ADAM, "pose", "down"]):
        try: subprocess.run(argv, timeout=180)
        except Exception as e: print("return step failed:", e)
    save(i, "已返回", f"第 {i+1} 步前未确认，已返回起点", started=t0); remember("returned", n=i + 1)


def builtin(cmd, step_num=None):
    kind = cmd[0]
    if kind == "say":      # hook for the TTS teammate: replace the print with a call to the speech service
        emit_speech(cmd[1], step=step_num, status="say")
        print("[播报]", cmd[1]); return 0, cmd[1]
    if kind == "hold":
        n = int(cmd[1])
        emit_speech(f"已到黄区，开始停留{n}秒。", step=step_num, status="hold")
        for k in range(n, 0, -1):
            print(f"[计时] 黄区停留，还剩 {k} 秒", flush=True); time.sleep(1)
        return 0, "hold done"
    if kind == "todo":
        print("[未实现]", cmd[1]); return 0, cmd[1]
    return None


LINK_WAIT_S = 120


def link_ok(wait=0):
    """All links up (robot, model server, client, robot data)? With wait > 0, keep checking until they are or time is up."""
    try:
        return subprocess.run([ADAM, "linkwait", str(wait)] if wait else [ADAM, "link"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=wait + 30).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def run_step(i, act):
    title, cmd, moves, expect, limit = STEPS[i][:5]; soft = len(STEPS[i]) > 5
    if not act:
        print(f"  {i+1:>2}. {title:<28} {'[会动]' if moves else '      '}  {' '.join(cmd)}"); return True
    print(f"\n=== 第 {i+1} 步：{title} ===", flush=True)
    b = builtin(cmd, step_num=i + 1)
    if b is not None:
        return b[0] == 0
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=limit, env=dict(os.environ, ADAM_YES="1"))
        out, rc = p.stdout, p.returncode
    except subprocess.TimeoutExpired as e:
        subprocess.run([ADAM, "halt"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        out, rc = (e.stdout or "") + "\n[超时，已发停止]", 124
    print(out[-1500:]); digest(title, out)
    if rc != 0 or (expect and expect not in out):
        why = f"返回码 {rc}" if rc != 0 else f"输出里没有「{expect}」"
        if soft:
            print(f"第 {i+1} 步未达预期（{why}），这一步只提醒，继续往下"); remember("warn", n=i + 1, title=title, why=why); return True
        print(f"第 {i+1} 步失败：{why}"); return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--act", action="store_true"); ap.add_argument("--pause", action="store_true")
    ap.add_argument("--from", dest="start", type=int, default=1); ap.add_argument("--only", type=int)
    ap.add_argument("--loops", type=int, default=1, help="repeat the cycle this many times")
    ap.add_argument("--ticket", action="store_true", help="操作票模式: ask before the key steps; no confirmation -> return to the start")
    ap.add_argument("--no-grasp", action="store_true", help="cruise only: skip looking for the sandbag, grasping, the holding check and delivery")
    a = ap.parse_args()
    idx = [a.only - 1] if a.only else list(range(a.start - 1, len(STEPS)))
    if a.no_grasp:
        idx = [i for i in idx if not any(k in STEPS[i][0] for k in SKIP_NO_GRASP)]
    if not a.act:
        print("任务步骤（预览，不执行）："); [run_step(i, False) for i in range(len(STEPS))]
        save(None, "预览"); print("\n加 --act 才会执行；加 --pause 每个会动的步骤前等回车。"); return 0
    t0 = time.strftime("%H:%M:%S"); titles = [s[0] for s in STEPS]; queue = list(idx) * max(1, a.loops if not a.only else 1); regrasps = 0; retries = {}; no_object = False
    if a.no_grasp:
        emit_speech("收到，开始底盘巡航。", status="start")
    while queue:
        i = queue.pop(0)
        save(i, "执行中", started=t0)
        tk = ticket_question(STEPS[i][0]) if a.ticket and not (no_object and "P5 → P1" in STEPS[i][0]) else None
        if tk:
            ans, choice = wait_confirm(i, tk["q"], t0)
            if tk["on_no"] == "home" and ans != "yes":
                go_home(i, t0); return 3
            if tk["on_no"] == "putdown" and ans != "yes":      # holding the sandbag, nobody approved carrying it out: leave it here
                emit_speech("没有确认。我把沙包放回原处，清洗后返回。", step=i + 1, status="return"); print("\n=== 操作票未确认：放回沙包，清洗后返回 ===", flush=True)
                subprocess.run([ADAM, "release", HAND], timeout=30); remember("putdown", n=i + 1); no_object = True
                keep = ("底盘：P3 → P4", "底盘：P4 → P5", "黄区洗消", "底盘：P1 → P0 回起点", "手臂：回到起点后完全放下")
                queue = [k for k in range(i + 1, len(STEPS)) if STEPS[k][0].startswith(keep)]      # this step (back off to P4) runs now, then the rest
            if tk["on_no"] == "table":
                if choice == "handover": emit_speech("交到手里的动作还没有训练好，这次我先放到桌面。", step=i + 1, status="say")
                elif ans == "timeout": emit_speech("没有回答，我按默认放到桌面。", step=i + 1, status="say")
                else: emit_speech("好，放到桌面。", step=i + 1, status="say")
            save(i, "执行中", started=t0)
        if a.pause and STEPS[i][2]:
            input(f"\n下一步会动：{STEPS[i][0]}。确认急停有人守着，按回车继续（Ctrl+C 放弃）…")
        if STEPS[i][2] and not link_ok():      # a moving step never starts on a broken link: wait for the reconnect
            print(f"\n连接断了，等待自动重连（最多 {LINK_WAIT_S} 秒）…", flush=True); save(i, "等待重连", started=t0); remember("link_wait", n=i + 1)
            if not link_ok(LINK_WAIT_S):
                emit_speech(f"第{i+1}步执行失败，已暂停。", step=i + 1, status="fail")
                save(i, "失败", f"第 {i+1} 步前连接没恢复，恢复后可用 --from {i+1} 继续", started=t0); remember("abort", n=i + 1, why="link"); return 1
            print("连接已恢复，继续", flush=True); save(i, "执行中", started=t0)
        ok = run_step(i, True); remember("step", n=i + 1, title=STEPS[i][0], ok=ok)
        if not ok and not link_ok() and retries.get(i, 0) < 2:      # the step failed because the link dropped: reconnect, then the same step again
            retries[i] = retries.get(i, 0) + 1; print(f"\n第 {i+1} 步中途断线，等重连后重做这一步（第 {retries[i]} 次）", flush=True)
            subprocess.run([ADAM, "halt"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); save(i, "等待重连", started=t0); remember("link_retry", n=i + 1)
            if link_ok(LINK_WAIT_S):
                queue.insert(0, i); continue
        if ok:
            continue
        if STEPS[i][0] == "确认：手里夹着东西" and regrasps < 2 and not a.only:
            regrasps += 1; print(f"\n没夹住，第 {regrasps} 次重抓：退回远位 → 抬手 → 重新对准 → 再抓")
            emit_speech(f"没有抓稳，准备第{regrasps}次重抓。", step=i + 1, status="regrasp")
            remember("regrasp", attempt=regrasps); queue = [titles.index(t) for t in REGRASP] + queue; continue
        emit_speech(f"第{i+1}步执行失败，已暂停。", step=i + 1, status="fail")
        save(i, "失败", f"第 {i+1} 步「{STEPS[i][0]}」失败，可用 --from {i+1} 重试", started=t0); remember("abort", n=i + 1); return 1
    if no_object:
        emit_speech("已回到起点。沙包留在红区原处。", status="return"); save(idx[-1], "已返回", "夹取后未确认带回：沙包已放回，清洗后返回起点", started=t0); remember("returned_no_object"); print("\n已返回（沙包留在红区）"); return 3
    save(idx[-1], "完成", started=t0); remember("done"); print("\n任务完成"); return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        subprocess.run([ADAM, "halt"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        emit_speech("任务已中断并停止。", status="abort")
        print("\n已中断，已发停止"); sys.exit(130)
