"""HTTP API client and mission watcher bridging the B70 voice agent to ui_server.py."""

from __future__ import annotations

import http.client
import json
import os
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

MOTION_COMMANDS = frozenset({"fullrun", "cruise", "resume", "navgo", "pose", "replay", "run"})
VLA_COMMANDS = frozenset({"fullrun", "run"})
WAYPOINT_NAMES = {
    "P0": "绿区起点",
    "P1": "抬手位",
    "P2": "绿区工作位",
    "P3": "红区工作位",
    "P4": "红区远位",
    "P5": "黄区原点",
}


@dataclass(frozen=True)
class RobotActionResult:
    ok: bool
    status_code: int
    speak_text: str
    message: str = ""
    cmd: str = ""
    arg: str = ""
    request_id: str = ""
    dry_run: bool = False
    busy: bool = False
    data: dict[str, Any] = field(default_factory=dict)


def _read_key(key: str = "", key_file: str | Path = "") -> str:
    env_key = os.environ.get("B70_UI_KEY", "").strip()
    if env_key:
        return env_key
    if key.strip():
        return key.strip()
    candidate = os.environ.get("B70_UI_KEY_FILE", "").strip() or str(key_file or "")
    if candidate:
        path = Path(candidate)
        if path.is_file():
            try:
                return path.read_text(encoding="utf-8").strip()
            except OSError:
                return ""
    return ""


class RobotApiClient:
    """Thread-safe client for B70's ui_server.py (port 18790)."""

    def __init__(
        self,
        url: str = "http://127.0.0.1:18790",
        *,
        key: str = "",
        key_file: str | Path = "/root/adam-data/ui/ui.key",
        enabled: bool | str = "auto",
        guarded: bool = True,
        dry_run: bool = False,
        timeout: float = 4.0,
        who: str = "voice",
        report=None,
    ) -> None:
        parsed = urlsplit(url)
        if parsed.scheme != "http":
            raise ValueError(f"Unsupported robot UI scheme: {parsed.scheme!r}")
        allow_remote = os.environ.get("B70_UI_ALLOW_REMOTE", "").strip() == "1"
        if not allow_remote and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Robot UI endpoint must be loopback unless B70_UI_ALLOW_REMOTE=1")

        self.url = url.rstrip("/")
        self._host = parsed.hostname or "127.0.0.1"
        self._port = parsed.port or 80
        self._base_path = parsed.path.rstrip("/")
        self.key = _read_key(key, key_file)
        self.timeout = float(timeout)
        self.who = who[:12] or "voice"
        self.report = report

        env_enabled = os.environ.get("B70_ROBOT_API", "").strip().lower()
        if env_enabled in {"1", "true", "yes", "on"}:
            self.enabled = True
        elif env_enabled in {"0", "false", "no", "off"}:
            self.enabled = False
        elif isinstance(enabled, bool):
            self.enabled = enabled
        else:
            self.enabled = bool(self.key)

        env_guarded = os.environ.get("B70_ROBOT_GUARDED", "").strip().lower()
        if env_guarded in {"1", "true", "yes", "on"}:
            self.guarded = True
        elif env_guarded in {"0", "false", "no", "off"}:
            self.guarded = False
        else:
            self.guarded = bool(guarded)

        env_dry = os.environ.get("B70_ROBOT_DRY_RUN", "").strip().lower()
        self.dry_run = dry_run or env_dry in {"1", "true", "yes", "on"}

        self._lock = threading.Lock()
        self._seen_requests: OrderedDict[str, RobotActionResult] = OrderedDict()
        self.last_voice_start_at: float = 0.0

    def _emit(self, event: str, **fields: Any) -> None:
        if self.report is not None:
            self.report(event, **fields)

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> tuple[int, dict[str, Any]]:
        if not self.key:
            return 401, {"ok": False, "error": "缺少控制面板口令"}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"X-Key": self.key}
        if body is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
        conn = http.client.HTTPConnection(
            self._host, self._port, timeout=timeout or self.timeout
        )
        try:
            conn.request(method, f"{self._base_path}{path}", body=body, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            try:
                data = json.loads(raw.decode("utf-8", errors="replace")) if raw else {}
            except json.JSONDecodeError:
                data = {"raw": raw.decode("utf-8", errors="replace")}
            return resp.status, data if isinstance(data, dict) else {"data": data}
        finally:
            conn.close()

    def get_state(self) -> tuple[bool, dict[str, Any], str]:
        if not self.enabled:
            return False, {}, "动作接口未开启"
        try:
            code, data = self._request("GET", "/api/state")
        except OSError as exc:
            return False, {}, f"控制面板未连接（{type(exc).__name__}）"
        if code == 401:
            return False, data, "控制面板口令不对"
        if code != 200:
            return False, data, str(data.get("error") or f"状态查询失败（{code}）")
        return True, data, ""

    def is_busy(self) -> bool:
        ok, state, _ = self.get_state()
        if not ok:
            return False
        job = state.get("job") or {}
        return bool(job.get("name"))

    def _record_request(self, request_id: str, result: RobotActionResult) -> RobotActionResult:
        if not request_id:
            return result
        with self._lock:
            self._seen_requests[request_id] = result
            while len(self._seen_requests) > 256:
                self._seen_requests.popitem(last=False)
        return result

    def _cached_request(self, request_id: str) -> RobotActionResult | None:
        if not request_id:
            return None
        with self._lock:
            return self._seen_requests.get(request_id)

    def start_task(
        self,
        cmd: str,
        arg: str = "",
        *,
        request_id: str = "",
        speak_on_accept: str = "",
        check_motion_ready: bool = True,
    ) -> RobotActionResult:
        req_id = request_id or uuid.uuid4().hex
        cached = self._cached_request(req_id)
        if cached is not None:
            self._emit("robot_task_dedup", request_id=req_id, cmd=cmd, arg=arg)
            return cached

        if not self.enabled:
            return RobotActionResult(
                ok=False,
                status_code=503,
                speak_text="我还没有连接控制面板，不能执行这个动作。",
                message="robot_api disabled",
                cmd=cmd,
                arg=arg,
                request_id=req_id,
            )

        moves = cmd in MOTION_COMMANDS
        if moves and not self.guarded:
            res = RobotActionResult(
                ok=False,
                status_code=400,
                speak_text="请先确认急停有人守着，我才能让机器人动。",
                message="guarded=False",
                cmd=cmd,
                arg=arg,
                request_id=req_id,
            )
            return self._record_request(req_id, res)

        ok, state, err = self.get_state()
        if not ok:
            if self.dry_run:
                res = RobotActionResult(
                    ok=True,
                    status_code=200,
                    speak_text=f"演练模式，准备执行{cmd}。",
                    message="dry_run without live panel",
                    cmd=cmd,
                    arg=arg,
                    request_id=req_id,
                    dry_run=True,
                )
                self._emit("robot_task_dry_run", request_id=req_id, cmd=cmd, arg=arg)
                return self._record_request(req_id, res)
            speak = "控制面板口令不对，请检查配置。" if "口令" in err else "控制面板没连上，我启动不了机器人。"
            res = RobotActionResult(
                ok=False,
                status_code=503,
                speak_text=speak,
                message=err,
                cmd=cmd,
                arg=arg,
                request_id=req_id,
            )
            return self._record_request(req_id, res)

        job = state.get("job") or {}
        if job.get("name"):
            label = str(job.get("label") or job.get("name"))
            res = RobotActionResult(
                ok=False,
                status_code=409,
                speak_text="我正在执行任务呢，要打断请说停止。",
                message=f"busy: {label}",
                cmd=cmd,
                arg=arg,
                request_id=req_id,
                busy=True,
            )
            self._emit("robot_task_rejected", request_id=req_id, cmd=cmd, reason="busy", active=label)
            return self._record_request(req_id, res)

        quick = state.get("quick") or {}
        pose = state.get("pose") or {}
        if check_motion_ready and moves:
            if quick.get("client") is False:
                res = RobotActionResult(
                    ok=False,
                    status_code=412,
                    speak_text="机器人客户端还没启动，先说启动客户端。",
                    message="adam-client is down",
                    cmd=cmd,
                    arg=arg,
                    request_id=req_id,
                )
                self._emit("robot_task_rejected", request_id=req_id, cmd=cmd, reason="client_down")
                return self._record_request(req_id, res)
            if cmd in VLA_COMMANDS and quick.get("server") is False:
                res = RobotActionResult(
                    ok=False,
                    status_code=412,
                    speak_text="模型服务没有在8000端口运行，先检查B70。",
                    message="model server port 8000 is down",
                    cmd=cmd,
                    arg=arg,
                    request_id=req_id,
                )
                self._emit("robot_task_rejected", request_id=req_id, cmd=cmd, reason="model_server_down")
                return self._record_request(req_id, res)
            if cmd in {"fullrun", "cruise", "resume", "navgo"} and "enc_age" in pose:
                enc_age = pose.get("enc_age")
                if enc_age is None or float(enc_age) > 5.0:
                    res = RobotActionResult(
                        ok=False,
                        status_code=412,
                        speak_text="没收到机器人轮速数据，先检查API模式和连接。",
                        message=f"stale chassis encoder enc_age={enc_age}",
                        cmd=cmd,
                        arg=arg,
                        request_id=req_id,
                    )
                    self._emit("robot_task_rejected", request_id=req_id, cmd=cmd, reason="stale_odometry", enc_age=enc_age)
                    return self._record_request(req_id, res)

        if self.dry_run:
            res = RobotActionResult(
                ok=True,
                status_code=200,
                speak_text=f"演练检查通过，将执行{cmd}。",
                message="dry_run",
                cmd=cmd,
                arg=arg,
                request_id=req_id,
                dry_run=True,
            )
            self._emit("robot_task_dry_run", request_id=req_id, cmd=cmd, arg=arg)
            return self._record_request(req_id, res)

        try:
            code, data = self._request(
                "POST",
                "/api/run",
                {
                    "cmd": cmd,
                    "arg": arg,
                    "who": self.who,
                    "guarded": self.guarded if moves else False,
                },
            )
        except OSError as exc:
            res = RobotActionResult(
                ok=False,
                status_code=503,
                speak_text="发送指令时断线了，任务没有启动。",
                message=str(exc),
                cmd=cmd,
                arg=arg,
                request_id=req_id,
            )
            return self._record_request(req_id, res)

        if code == 200 and data.get("ok"):
            if cmd in {"fullrun", "cruise"}:
                self.last_voice_start_at = time.monotonic()
            self._emit("robot_task_started", request_id=req_id, cmd=cmd, arg=arg)
            return self._record_request(
                req_id,
                RobotActionResult(
                    ok=True,
                    status_code=200,
                    speak_text=speak_on_accept or "收到，已开始执行。",
                    message=str(data.get("msg") or "ok"),
                    cmd=cmd,
                    arg=arg,
                    request_id=req_id,
                    data=data,
                ),
            )

        msg = str(data.get("msg") or data.get("error") or f"code={code}")
        self._emit("robot_task_rejected", request_id=req_id, cmd=cmd, arg=arg, status=code, message=msg)
        speak = "我正在执行任务呢，要打断请说停止。" if code == 409 else "这次指令没有启动成功，请看面板日志。"
        return self._record_request(
            req_id,
            RobotActionResult(
                ok=False,
                status_code=code,
                speak_text=speak,
                message=msg,
                cmd=cmd,
                arg=arg,
                request_id=req_id,
                busy=(code == 409),
                data=data,
            ),
        )

    def stop_task(self, *, confirm_timeout: float = 3.5) -> RobotActionResult:
        if not self.enabled:
            return RobotActionResult(
                ok=False,
                status_code=503,
                speak_text="我还没有连接动作接口，不能执行停止。",
                message="robot_api disabled",
                cmd="stop",
            )
        if self.dry_run:
            self._emit("robot_stop_dry_run")
            return RobotActionResult(
                ok=True,
                status_code=200,
                speak_text="演练模式，已模拟发送停止。",
                message="dry_run stop",
                cmd="stop",
                dry_run=True,
            )
        try:
            code, data = self._request("POST", "/api/stop", {"who": self.who}, timeout=6.0)
        except OSError as exc:
            self._emit("robot_stop_error", message=str(exc))
            return RobotActionResult(
                ok=False,
                status_code=503,
                speak_text="停止请求发送失败，请立刻按物理急停！",
                message=str(exc),
                cmd="stop",
            )

        if code != 200:
            return RobotActionResult(
                ok=False,
                status_code=code,
                speak_text="停止指令被拒绝，请立刻按物理急停！",
                message=str(data.get("error") or data.get("msg") or code),
                cmd="stop",
                data=data,
            )

        deadline = time.monotonic() + confirm_timeout
        stopped = False
        while time.monotonic() < deadline:
            ok, state, _ = self.get_state()
            if ok and not (state.get("job") or {}).get("name"):
                stopped = True
                break
            time.sleep(0.15)

        self._emit("robot_stop_sent", confirmed=stopped)
        if stopped:
            return RobotActionResult(
                ok=True,
                status_code=200,
                speak_text="已停止，机器人已停稳。",
                message="stopped_confirmed",
                cmd="stop",
                data=data,
            )
        return RobotActionResult(
            ok=True,
            status_code=202,
            speak_text="已发送停止，程序正在退出，请盯好急停。",
            message="stop_sent_unconfirmed",
            cmd="stop",
            data=data,
        )

    def query_status(self) -> RobotActionResult:
        ok, state, err = self.get_state()
        if not ok:
            return RobotActionResult(
                ok=False,
                status_code=503,
                speak_text="我现在连不上控制面板，查不到状态。",
                message=err,
                cmd="state",
            )
        job = state.get("job") or {}
        mission = state.get("mission") or {}
        pose = state.get("pose") or {}

        if job.get("name"):
            if mission and mission.get("status") == "执行中" and mission.get("current"):
                cur = int(mission["current"])
                steps = mission.get("steps") or []
                title = ""
                if 1 <= cur <= len(steps):
                    title = str(steps[cur - 1].get("title", "")).split("：", 1)[-1]
                text = f"正在执行第{cur}步，{title[:16]}。"
            else:
                label = str(job.get("label") or job.get("name"))
                text = f"正在执行{label[:18]}。"
        elif mission and mission.get("status") == "失败":
            cur = int(mission.get("current") or 0)
            text = f"任务在第{cur}步失败了，现在停着。"
        elif pose and pose.get("known", True) and "right_m" in pose and "forward_m" in pose:
            r_cm = round(float(pose["right_m"]) * 100)
            f_cm = round(float(pose["forward_m"]) * 100)
            text = f"当前空闲，停在右{r_cm}前{f_cm}厘米。"
        else:
            text = "当前空闲，正在待命。"

        return RobotActionResult(
            ok=True,
            status_code=200,
            speak_text=text,
            message="ok",
            cmd="state",
            data=state,
        )


def _summarize_step(step_num: int, title: str) -> str:
    """Keep step announcements short (<36 chars) for TTS and validator."""
    for wp, label in WAYPOINT_NAMES.items():
        if wp in title:
            if "起点" in title and "回" in title:
                return "正在返回起点。"
            if "近" in title:
                return ""
            return f"正在前往{label}。"
    if "抓取" in title:
        return "正在抓取沙包。"
    if "放下" in title or "张开" in title:
        return "准备放下沙包。"
    if "抬到起始" in title:
        return "手臂正在抬到起始姿态。"
    return ""


class MissionWatcher:
    """Poll ui_server /api/state and emit real-state announcements without duplicating history."""

    def __init__(self, robot_api: RobotApiClient) -> None:
        self.robot_api = robot_api
        self._initialized = False
        self._last_speech_key: tuple[Any, ...] | None = None
        self._last_step_key: tuple[Any, ...] | None = None
        self._last_job_name: str | None = None
        self._last_history_t: str | None = None

    def poll(self) -> list[str]:
        if not self.robot_api.enabled:
            return []
        ok, state, _ = self.robot_api.get_state()
        if not ok:
            return []

        speech_items = state.get("speech") or []
        mission = state.get("mission") or {}
        job = state.get("job") or {}
        history = state.get("history") or []
        job_name = job.get("name")
        cur_step = mission.get("current")
        m_status = mission.get("status")
        step_key = (m_status, cur_step, mission.get("started"))
        top_hist = history[0] if history else None
        hist_key = f"{top_hist.get('t')}:{top_hist.get('cmd')}:{top_hist.get('rc')}" if top_hist else None

        if not self._initialized:
            self._initialized = True
            if speech_items:
                last = speech_items[-1]
                self._last_speech_key = (last.get("seq"), last.get("ts"), last.get("text"))
            self._last_step_key = step_key
            self._last_job_name = job_name
            self._last_history_t = hist_key
            return []

        utterances: list[str] = []

        # 1. Explicit mission.py speech hooks (`emit_speech`)
        if speech_items:
            new_items = []
            for item in reversed(speech_items):
                key = (item.get("seq"), item.get("ts"), item.get("text"))
                if key == self._last_speech_key:
                    break
                new_items.append(item)
            if new_items:
                new_items.reverse()
                last = new_items[-1]
                self._last_speech_key = (last.get("seq"), last.get("ts"), last.get("text"))
                for item in new_items:
                    txt = str(item.get("text") or "").strip()
                    if not txt:
                        continue
                    if (
                        "收到指令" in txt
                        and (time.monotonic() - getattr(self.robot_api, "last_voice_start_at", 0.0)) < 6.0
                    ):
                        continue
                    utterances.append(txt)

        # 2. Step-level transitions when mission.py runs without explicit `say` on that step
        if mission and step_key != self._last_step_key:
            self._last_step_key = step_key
            if m_status == "执行中" and isinstance(cur_step, int) and not utterances:
                steps = mission.get("steps") or []
                if 1 <= cur_step <= len(steps):
                    summary = _summarize_step(cur_step, str(steps[cur_step - 1].get("title", "")))
                    if summary:
                        utterances.append(summary)
            elif m_status == "完成" and not any("完成" in u for u in utterances):
                utterances.append("本轮任务完成。")
            elif m_status == "失败" and not any("失败" in u for u in utterances):
                utterances.append(f"第{cur_step}步执行失败，任务已暂停。")

        # 3. Single-command completion/failure (e.g., navgo, pose, start) when not already covered
        if self._last_job_name and not job_name and hist_key and hist_key != self._last_history_t:
            self._last_history_t = hist_key
            if top_hist and not utterances and self._last_job_name in {"navgo", "pose", "start", "check"}:
                rc = top_hist.get("rc")
                cmd_label = str(top_hist.get("cmd") or self._last_job_name).split("：", 1)[-1]
                if rc == 0:
                    utterances.append(f"{cmd_label[:14]}已完成。")
                elif rc is not None and rc != 130:
                    utterances.append(f"{cmd_label[:12]}异常退出，返回码{rc}。")
        elif hist_key:
            self._last_history_t = hist_key

        self._last_job_name = job_name
        return utterances
