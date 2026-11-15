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
    "watch": (lambda a: [ADAM, "watch", str(min(max(int(a or 20), 5), 120))], False, "看沙包（只看不动）"),
    "replay": (lambda a: [ADAM, "replay"], True, "回放昨晚动作"),
    "pose": (lambda a: [ADAM, "pose"], True, "手臂到起始姿态"),
    "navwhere": (lambda a: [ADAM, "nav", "where"], False, "底盘：现在在哪"),
    "navreset": (lambda a: [ADAM, "nav", "reset", wp(a)], False, "底盘：设定当前位置"),
    "navplan": (lambda a: [ADAM, "nav", "plan", wp(a)], False, "底盘：预览路线"),
    "navgo": (lambda a: [ADAM, "nav", "go", wp(a)], True, "底盘：开到点位"),
    "missionplan": (lambda a: ["/usr/bin/python3", "/root/adam-data/ui/mission.py"], False, "任务：预览步骤"),
    "run": (lambda a: [ADAM, "run", str(min(max(int(a or 15), 5), 60))], True, "模型抓取"),
}


def wp(a):
    a = str(a or "")
    if a not in ("P0", "P1", "P2", "P3", "P4", "P5"):
        raise ValueError("bad waypoint")
    return a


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


def quick():
    def sh(c):
        try:
            return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=4).stdout.strip()
        except Exception:
            return ""
    return {"server": bool(sh("ss -ltn | grep ':8000 '")), "client": "Up" in sh("docker ps --filter name=^adam-client$ --format '{{.Status}}'"),
            "video": bool(sh("ss -uln | grep ':8890 '")), "load": sh("cut -d' ' -f1 /proc/loadavg")}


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
        if not self.authed():
            return self.send(401, {"error": "口令不对"})
        if self.path.startswith("/api/floor"):
            try:
                return self.send(200, open(os.path.join(HERE, "floor.jpg"), "rb").read(), "image/jpeg")
            except Exception:
                return self.send(404, {"error": "no floor image"})
        if self.path.startswith("/api/map"):
            return self.send(200, jread(NAVDIR + "/nav/waypoints.json") or {})
        if self.path.startswith("/api/pose"):
            return self.send(200, {"pose": jread(NAVDIR + "/nav_pose.json"), "now": time.time()})
        if self.path.startswith("/api/state"):
            with lock:
                j = {"name": job["name"], "label": job["label"], "who": job["who"], "sec": int(time.time() - job["since"]) if job["since"] else 0}
            trials = []
            if os.path.exists(TRIALS):
                trials = [json.loads(l) for l in open(TRIALS, encoding="utf-8").read().splitlines()[-30:] if l.strip()]
            return self.send(200, {"job": j, "log": list(logbuf)[-120:], "history": list(history), "quick": quick(), "trials": trials, "pose": jread(NAVDIR + "/nav_pose.json"), "now": time.time(), "mission": jread(os.path.join(HERE, "mission.json")),
                                   "cmds": {k: {"label": v[2], "moves": v[1]} for k, v in CMDS.items()}})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.authed():
            return self.send(401, {"error": "口令不对"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or b"{}")
        except Exception:
            return self.send(400, {"error": "bad json"})
        who = str(body.get("who", ""))[:12] or "匿名"
        if self.path == "/api/run":
            code, msg = start(str(body.get("cmd")), body.get("arg"), who, bool(body.get("guarded")))
            return self.send(code, {"ok": code == 200, "msg": msg})
        if self.path == "/api/stop":
            code, msg = halt(who)
            return self.send(code, {"ok": True, "msg": msg})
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
