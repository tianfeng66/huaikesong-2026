#!/usr/bin/env python3
"""开场自检: everything that must be right before a run, checked WITHOUT moving the robot (about 10 s).
Prints one line per item ("OK  ..." / "BAD ..." + what to do) and ends with SELFCHECK OK / SELFCHECK n BAD.  Exit code = number of BAD items.
The file list in manifest.json (written by src/ui/make_manifest.py at deploy time) catches programs that were overwritten by an older copy."""
import hashlib, json, os, socket, subprocess, sys, time
A = "/root/adam-data"; HERE = os.path.dirname(os.path.abspath(__file__)); bad = 0


def say(ok, name, detail="", fix=""):
    global bad
    bad += 0 if ok else 1
    print(("OK   " if ok else "BAD  ") + name + (f"：{detail}" if detail else "") + (f" → {fix}" if fix and not ok else ""), flush=True)


def port(p, host="127.0.0.1"):
    try:
        socket.create_connection((host, p), timeout=2).close(); return True
    except Exception:
        return False


def sh(cmd, t=12):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=t).stdout
    except Exception:
        return ""


# 1 robot + data
say(subprocess.call("ping -c1 -W1 192.168.31.27 >/dev/null 2>&1", shell=True) == 0, "机器人在线", "192.168.31.27", "检查机器人电源和网线")
try:
    d = json.load(open(A + "/deploy/outputs/nav_pose.json")); age = time.time() - d["epoch"]
    say(age < 2 and (d.get("enc_age") or 0) < 2, "机器人数据在更新", f"{age:.1f} 秒前", "面板点「启动客户端」；仍不行就等 30 秒让看门狗重连")
    aa = d.get("arm_age") if d.get("arm_age") is not None else 9
    say(aa < 2, "手臂关节数据", f"{aa:.1f} 秒前" if aa < 2 else "过期", "重启客户端")
    say(bool(d.get("known")), "底盘位置已知", f"右 {d['right_m']*100:.0f} cm，前 {d['forward_m']*100:.0f} cm", "把车停到黄区记号，面板点「设定当前位置 P5」")
except Exception as e:
    say(False, "机器人数据在更新", "读不到里程计文件", "面板点「启动客户端」")
# 2 API mode: are the robot-side subscribers there?
topics = sh("docker exec adam-client timeout -s KILL 8 /usr/local/bin/openpi-client-entrypoint.sh ros2 topic list 2>/dev/null")
if topics.strip():
    api = "/api/chassis/velocity" in topics and "/api/left_arm/joint_cmd" in topics
    say(api, "机器人在 API 模式（能收程序指令）", "" if api else "现在是 VR 遥操作模式", "在机器人上切到 API 模式")
else:
    say(False, "机器人在 API 模式", "客户端没应答，查不了", "面板点「启动客户端」后再自检")
# 3 model
say(port(8000), "抓取模型服务", "端口 8000", "告诉助手")
try:
    m = open(A + "/infer/current_model.txt").read().strip(); say(True, "当前模型", m + ("（默认）" if "v1b" in m else "（不是默认的 V1，用哪只手要选左/右）"))
except Exception:
    say(False, "当前模型", "读不到", "面板点「后端切到 v1」")
for n in ("adam_v1b_14508_pytorch", "adam_v2_5999_pytorch", "adam_v3_15999_pytorch"):
    if not os.path.exists(f"{A}/infer/out/{n}/model.safetensors"): say(False, "模型文件 " + n, "缺失", "告诉助手")
# 4 waypoints
try:
    w = json.load(open(A + "/deploy/outputs/nav/waypoints.json"))["waypoints"]; miss = [p for p in ("P0", "P1", "P2", "P3", "P4", "P5") if p not in w]
    say(not miss, "6 个点位", "齐全" if not miss else "缺 " + ",".join(miss), "重新标定")
except Exception:
    say(False, "6 个点位", "点位文件读不到", "告诉助手")
try:
    sp = float(open(A + "/deploy/outputs/nav/speed.txt").read().strip()); say(True, "底盘倍速", f"{sp:g} 倍" + ("" if sp == 1 else "（不是 1 倍，留意）"))
except Exception:
    say(True, "底盘倍速", "1 倍")
# 5 programs not overwritten
try:
    man = json.load(open(os.path.join(HERE, "manifest.json"))); old = []
    for path, md5 in man["files"].items():
        try:
            if hashlib.md5(open(path, "rb").read()).hexdigest() != md5: old.append(os.path.basename(path))
        except Exception:
            old.append(os.path.basename(path) + "(缺)")
    say(not old, f"程序文件是最新版（{len(man['files'])} 个，{man['at']} 的版本）", "" if not old else "被改动：" + "、".join(old), "告诉助手重新安装；装好前不要跑任务")
except Exception:
    say(False, "程序文件是最新版", "没有版本清单", "告诉助手")
steps = sh(f"python3 {A}/ui/mission.py 2>/dev/null | grep -c '^ *[0-9]*\\. '").strip()
say(steps == "20", "任务流程", f"{steps or '?'} 步", "应该是 20 步；不是说明流程程序是旧版，告诉助手")
# 6 voice
say(port(18137), "语音合成服务（甄嬛音）", "端口 18137", "告诉语音的队友；不影响机器人干活，只是不出声")
n = len(os.listdir(os.path.join(HERE, "tts_cache"))) if os.path.isdir(os.path.join(HERE, "tts_cache")) else 0
say(n >= 100, "已合成的固定语音", f"{n} 句", "机器人空闲时会自动补")
say(os.path.isdir("/root/breeze-b70-test/asr-robot"), "语音识别模型", "", "告诉语音的队友")
# 7 services, disk
for s in ("adam-ui", "adam-watch"):
    say(sh(f"systemctl is-active {s}").strip() == "active", "服务 " + s, "", "告诉助手")
free = int(sh("df -BG --output=avail /root | tail -1").strip().rstrip("G") or 0)
say(free > 20, "算力机磁盘", f"剩 {free} GB", "清理 /root/adam-data/bags 里的 zip")
print("SELFCHECK OK：可以开始" if not bad else f"SELFCHECK {bad} BAD：先处理打 BAD 的项", flush=True)
sys.exit(min(bad, 9))
