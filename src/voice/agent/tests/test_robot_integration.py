from __future__ import annotations

import json
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import httpx2  # type: ignore  # noqa: F401
except ModuleNotFoundError:
    _stub = types.ModuleType("httpx2")
    _stub.HTTPError = Exception
    _stub.Timeout = lambda *a, **kw: None
    _stub.Client = lambda *a, **kw: None
    sys.modules["httpx2"] = _stub

from agent.core import Agent, Context
from agent.memory import MemoryStore
from agent.robot_api import MissionWatcher, RobotApiClient
from agent.run_agent_turn import TRUSTED_SOURCES
from agent.server_voice_service import EchoGuard, PcmRmsTracker, WakeGate, is_filler_utterance
from agent.skills import default_skills, is_robot_stop_command, is_strict_robot_stop_command
from pc_voice_loop import State, build_remote_command


class FakeChat:
    def stream(self, user_text: str, ctx):
        yield "好呀，我在听呢～"


class MockUiState:
    def __init__(self) -> None:
        self.key = "test-secret-key"
        self.calls: list[tuple[str, dict]] = []
        self.job: dict = {"name": None, "label": None, "who": "", "sec": 0}
        self.quick: dict = {"server": True, "client": True, "video": True, "load": "0.1"}
        self.pose: dict = {"known": True, "right_m": 1.51, "forward_m": 0.38, "heading_rad": 0.0}
        self.mission: dict | None = None
        self.speech: list[dict] = []
        self.history: list[dict] = []


def start_mock_ui(state: MockUiState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code: int, payload: dict) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("X-Key", "") != state.key:
                return self._send(401, {"error": "口令不对"})
            if self.path == "/api/state":
                return self._send(
                    200,
                    {
                        "job": state.job,
                        "quick": state.quick,
                        "pose": state.pose,
                        "mission": state.mission,
                        "speech": state.speech,
                        "history": state.history,
                    },
                )
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.headers.get("X-Key", "") != state.key:
                return self._send(401, {"error": "口令不对"})
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            state.calls.append((self.path, body))
            if self.path == "/api/run":
                cmd = body.get("cmd")
                moves = cmd in {"fullrun", "cruise", "resume", "navgo", "pose", "replay", "run"}
                if moves and not body.get("guarded"):
                    return self._send(400, {"ok": False, "msg": "必须确认急停"})
                if state.job.get("name"):
                    return self._send(409, {"ok": False, "msg": "busy"})
                state.job = {"name": cmd, "label": cmd, "who": body.get("who", ""), "sec": 0}
                return self._send(200, {"ok": True, "msg": "ok"})
            if self.path == "/api/stop":
                state.job = {"name": None, "label": None, "who": "", "sec": 0}
                return self._send(200, {"ok": True, "msg": "已发送停止"})
            return self._send(404, {"error": "not found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}"


def make_agent(tmp_path, url: str, key: str = "test-secret-key", **api_kw):
    memory = MemoryStore(tmp_path / "memory.json")
    robot_api = RobotApiClient(url=url, key=key, enabled=True, **api_kw)
    agent = Agent(default_skills(), FakeChat(), memory, robot_api=robot_api)
    return agent, memory, robot_api


def run_utterance(agent: Agent, memory: MemoryStore, text: str, request_id: str = ""):
    ctx = Context(session_id="test", user_text=text, memory=memory, request_id=request_id)
    events = list(agent.respond(text, ctx))
    route = next(e for e in events if e.kind == "route")
    reply = next(e for e in events if e.kind == "text")
    return route, reply


def test_full_chain_voice_trigger_and_hand_selection(tmp_path):
    ui = MockUiState()
    server, url = start_mock_ui(ui)
    try:
        agent, memory, _ = make_agent(tmp_path, url)
        route, reply = run_utterance(agent, memory, "请把沙包递给我", request_id="req-1")
        assert route.skill == "deliver_policy"
        assert route.source in TRUSTED_SOURCES
        assert "已启动取沙包全流程" in reply.text
        assert ui.calls[-1] == (
            "/api/run",
            {"cmd": "fullrun", "arg": "1:right", "who": "voice", "guarded": True},
        )

        # Idle again, test left-hand voice trigger
        ui.job = {"name": None, "label": None, "who": "", "sec": 0}
        route2, _ = run_utterance(agent, memory, "用左手把沙包递给我", request_id="req-2")
        assert route2.skill == "deliver_policy"
        assert ui.calls[-1][1]["arg"] == "1:left"

        # Spoken "现在请你晚点的跑遍流程" must NOT hijack to TimeSkill
        ui.job = {"name": None, "label": None, "who": "", "sec": 0}
        route3, _ = run_utterance(agent, memory, "现在请你晚点的跑遍流程", request_id="req-3")
        assert route3.skill == "deliver_policy"
        assert ui.calls[-1][1]["cmd"] == "fullrun"

        # Spoken "把下包递给我" (Zipformer homophone for 沙包) must also trigger fullrun
        ui.job = {"name": None, "label": None, "who": "", "sec": 0}
        route4, _ = run_utterance(agent, memory, "把下包递给我", request_id="req-4")
        assert route4.skill == "deliver_policy"
        assert ui.calls[-1][1]["cmd"] == "fullrun"
    finally:
        server.shutdown()


def test_navigation_waypoints_and_cruise(tmp_path):
    ui = MockUiState()
    server, url = start_mock_ui(ui)
    try:
        agent, memory, _ = make_agent(tmp_path, url)
        cases = [
            ("去红区", "navgo", "P3"),
            ("去黄区", "navgo", "P5"),
            ("回起点", "navgo", "P0"),
            ("去绿区工作位", "navgo", "P2"),
            ("底盘巡航一圈", "cruise", "1"),
            ("从黄区回去", "resume", "13:right"),
            ("从第13步继续", "resume", "13:right"),
            ("手臂准备", "pose", "right"),
            ("把这里设为起点", "navreset", "P0"),
            ("切换V2模型", "model", "v2"),
        ]
        for idx, (utterance, expected_cmd, expected_arg) in enumerate(cases):
            ui.job = {"name": None, "label": None, "who": "", "sec": 0}
            route, _ = run_utterance(agent, memory, utterance, request_id=f"nav-{idx}")
            assert route.skill == "motion_policy"
            expected_guarded = expected_cmd not in {"navreset", "model"}
            assert ui.calls[-1] == (
                "/api/run",
                {"cmd": expected_cmd, "arg": expected_arg, "who": "voice", "guarded": expected_guarded},
            )
    finally:
        server.shutdown()


def test_negation_ambiguity_and_unknown_object_never_actuate(tmp_path):
    ui = MockUiState()
    server, url = start_mock_ui(ui)
    try:
        agent, memory, _ = make_agent(tmp_path, url)
        for idx, text in enumerate(
            [
                "不要把沙包递给我",
                "别去红区",
                "不用抓了",
                "把那个给我",
                "把水杯递给我",
            ]
        ):
            route, reply = run_utterance(agent, memory, text, request_id=f"safe-{idx}")
            assert route.source == "policy"
            assert reply.text
        assert ui.calls == []
    finally:
        server.shutdown()


def test_idempotency_busy_preflight_and_stop(tmp_path):
    ui = MockUiState()
    server, url = start_mock_ui(ui)
    try:
        agent, memory, robot_api = make_agent(tmp_path, url)

        # Idempotent duplicate request_id only posts once
        run_utterance(agent, memory, "去红区", request_id="same-id")
        run_utterance(agent, memory, "去红区", request_id="same-id")
        assert len(ui.calls) == 1

        # Different request_id while busy gets rejected cleanly
        _, busy_reply = run_utterance(agent, memory, "去黄区", request_id="other-id")
        assert "正在执行任务" in busy_reply.text
        assert len(ui.calls) == 1

        # Stop command calls /api/stop and confirms idle
        route, stop_reply = run_utterance(agent, memory, "停下来", request_id="stop-1")
        assert route.skill == "stop_robot"
        assert "已停止" in stop_reply.text
        assert ui.calls[-1][0] == "/api/stop"

        # Pre-flight: client down blocks motion
        ui.quick["client"] = False
        _, client_reply = run_utterance(agent, memory, "把沙包递给我", request_id="pf-1")
        assert "客户端还没启动" in client_reply.text

        # Pre-flight: model server down blocks fullrun
        ui.quick["client"] = True
        ui.quick["server"] = False
        _, srv_reply = run_utterance(agent, memory, "把沙包递给我", request_id="pf-2")
        assert "8000" in srv_reply.text

        # Guarded=False blocks motion
        ui.quick["server"] = True
        robot_api.guarded = False
        _, guard_reply = run_utterance(agent, memory, "去红区", request_id="pf-3")
        assert "急停" in guard_reply.text
    finally:
        server.shutdown()


def test_status_query_and_mission_watcher(tmp_path):
    ui = MockUiState()
    ui.job = {"name": "fullrun", "label": "总流程", "who": "voice", "sec": 5}
    ui.mission = {
        "steps": [
            {"n": 1, "title": "播报：收到指令"},
            {"n": 6, "title": "底盘：P2 → P3 平移到红区工作位"},
        ],
        "current": 1,
        "status": "执行中",
        "started": "12:00:00",
    }
    server, url = start_mock_ui(ui)
    try:
        agent, memory, robot_api = make_agent(tmp_path, url)
        watcher = MissionWatcher(robot_api)
        assert watcher.poll() == []  # baseline snapshot does not replay history

        route, status_reply = run_utterance(agent, memory, "现在到哪一步了")
        assert route.skill == "robot_status"
        assert "第1步" in status_reply.text

        # Mission advances + speech hook fires
        ui.mission["current"] = 2
        ui.speech.append({"seq": 1, "ts": 1.0, "text": "已到黄区，开始停留12秒。"})
        announcements = watcher.poll()
        assert announcements == ["已到黄区，开始停留12秒。"]

        # Mission completes
        ui.mission["status"] = "完成"
        ui.job = {"name": None, "label": None, "who": "", "sec": 0}
        assert watcher.poll() == ["本轮任务完成。"]
    finally:
        server.shutdown()


def test_wake_gate_echo_guard_and_remote_cmd():
    gate = WakeGate("你好小B,小B你好,小B", window_s=10.0)
    assert gate.check("随便聊一句", now=1.0) == (False, "", False)
    assert gate.check("你好小B，把沙包递给我", now=2.0) == (True, "把沙包递给我", False)
    assert gate.check("小b你好，把沙包递给我", now=2.5) == (True, "把沙包递给我", False)
    assert gate.check("小逼你好把沙包递给我", now=2.6) == (True, "把沙包递给我", False)
    assert gate.check("何必你在干什么小 B", now=20.0) == (True, "何必你在干什么", False)
    assert gate.check("喂喂小 V你在干嘛", now=40.0) == (True, "喂喂你在干嘛", False)
    # Within active window, follow-up accepted without repeating wake word
    assert gate.check("现在到哪一步", now=5.0) == (True, "现在到哪一步", False)
    # Expired window blocks normal text, but stop bypasses wake gate!
    assert gate.check("去红区", now=20.0) == (False, "", False)
    assert gate.check("停下来", allow_bypass=True, now=20.0) == (True, "停下来", False)
    assert is_robot_stop_command("停止")
    assert not is_robot_stop_command("不要说了")

    echo = EchoGuard(window_s=2.5)
    echo.record("收到，已启动取沙包全流程。", now=10.0)
    assert echo.is_echo("已启动取沙包全流程", now=11.0)
    assert not echo.is_echo("停止", now=11.0)
    assert not echo.is_echo("已启动取沙包全流程", now=15.0)

    cmd = build_remote_command(
        robot_api="on",
        guarded=True,
        dry_run=True,
        wake_words="你好小B",
    )
    assert "agent_config.json" in cmd
    assert "B70_VOICE_DENOISE=1" in cmd
    assert "B70_ROBOT_API=1" in cmd
    assert "B70_ROBOT_DRY_RUN=1" in cmd
    assert "B70_WAKE_WORDS=" in cmd


def test_pc_state_unmutes_even_when_turn_end_precedes_second_pcm_chunk():
    import time

    st = State()
    st.hold_playing(3.0)
    assert st.is_playing()
    # Chunk 1 arrives while turn_end already processed on stderr
    st.begin_audio_write()
    st.on_playback_event_end(0.55)  # stderr turn_end arrives before write finishes
    assert st.is_playing()
    st.end_audio_write(0.1)
    # Chunk 2 arrives AFTER turn_end already fired (the previous permanent-mute race!)
    st.begin_audio_write()
    assert st.is_playing()
    st.end_audio_write(0.05)
    time.sleep(0.08)
    assert not st.is_playing()


def test_strict_shout_stop_requires_xiaob_and_loudness(tmp_path):
    import numpy as np

    # Strict stop requires wake word ("小B快停下来"), ignoring bare "停下来" from bystanders
    assert is_strict_robot_stop_command("小B快停下来", ["你好小B", "小B"])
    assert is_strict_robot_stop_command("小逼快停下来", ["你好小B", "小B"])
    assert not is_strict_robot_stop_command("停下来", ["你好小B", "小B"])
    assert not is_strict_robot_stop_command("别动", ["你好小B", "小B"])

    gate = WakeGate("你好小B,小B", window_s=10.0)
    assert gate.check("停下来", allow_bypass=True, require_wake_for_stop=True, now=1.0) == (False, "", False)
    assert gate.check("小B快停下来", allow_bypass=True, require_wake_for_stop=True, now=1.0) == (True, "快停下来", False)

    # Even inside an active wake window, StopRobotSkill respects stop_require_wake=True
    ui = MockUiState()
    ui.job = {"name": "fullrun", "label": "总流程", "who": "voice", "sec": 5}
    server, url = start_mock_ui(ui)
    try:
        agent, memory, _ = make_agent(tmp_path, url)
        ctx_bare = Context(
            session_id="test",
            user_text="停下来",
            memory=memory,
            stop_require_wake=True,
            wake_words=("你好小B", "小B"),
        )
        events_bare = list(agent.respond("停下来", ctx_bare))
        assert events_bare[0].skill != "stop_robot"
        assert ui.calls == []

        ctx_strict = Context(
            session_id="test",
            user_text="小B快停下来",
            memory=memory,
            stop_require_wake=True,
            wake_words=("你好小B", "小B"),
        )
        events_strict = list(agent.respond("小B快停下来", ctx_strict))
        assert events_strict[0].skill == "stop_robot"
        assert ui.calls[-1][0] == "/api/stop"
    finally:
        server.shutdown()

    # RMS tracker distinguishes quiet background vs loud shout
    tracker = PcmRmsTracker()
    quiet = (np.ones(512, dtype=np.int16) * 200).tobytes()
    shout = (np.ones(512, dtype=np.int16) * 2500).tobytes()
    tracker.push_pcm(quiet, now=10.0)
    assert tracker.peak_rms(3.0, now=10.5) < 900.0
    tracker.push_pcm(shout, now=11.0)
    assert tracker.peak_rms(3.0, now=11.5) >= 900.0

    cmd = build_remote_command(stop_min_rms=1200.0, stop_require_wake=True)
    assert "B70_STOP_REQUIRE_WAKE=1" in cmd
    assert "B70_STOP_MIN_RMS=1200.0" in cmd

    assert is_filler_utterance("那")
    assert is_filler_utterance("嗯")
    assert not is_filler_utterance("把沙包递给我")


def test_zhenhuan_easter_egg_corpus_and_validator(tmp_path):
    from agent.validator import validate

    ui = MockUiState()
    server, url = start_mock_ui(ui)
    try:
        agent, memory, _ = make_agent(tmp_path, url)
        corpus = [
            ("你觉得华妃怎么样", "华妃虽跋扈"),
            ("你怎么看皇后", "皇后表面端庄"),
            ("逆风如解意下一句", "容易莫摧残"),
            ("这福气给你要不要", "留给本宫"),
            ("给怀客松比赛加个油", "拔得头筹"),
            ("做个自我介绍吧", "住在B70里的甄嬛"),
            ("翠果打烂她的嘴", "翠果"),
        ]
        for user_text, expected_sub in corpus:
            route, reply = run_utterance(agent, memory, user_text)
            assert route.skill == "zhenhuan_banter"
            assert expected_sub in reply.text
            assert validate(user_text, reply.text) == ""
        assert ui.calls == []
    finally:
        server.shutdown()
