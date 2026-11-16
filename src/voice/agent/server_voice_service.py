"""Persistent multi-turn voice service: ASR -> agent / robot API -> TTS, one process."""

from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np

RELEASE = Path(__file__).resolve().parent.parent
if str(RELEASE) not in sys.path:
    sys.path.insert(0, str(RELEASE))

from agent.config import build_agent
from agent.robot_api import MissionWatcher
from agent.run_agent_turn import iter_events, report, respond
from agent.skills import is_robot_stop_command, is_strict_robot_stop_command

ASR_ROOT = "/root/breeze-b70-test/asr-robot"


def _norm(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKC", text)
        if not ch.isspace() and not unicodedata.category(ch).startswith("P")
    )


class WakeGate:
    """Optional wake-word gate with active conversation window and stop bypass."""

    _XIAOB_ALIASES = (
        "小b", "小v", "小p", "小比", "小毕", "小笔",
        "小币", "小必", "小壁", "小逼", "小鼻", "小臂", "小贝", "小弟", "小米",
    )

    def __init__(self, words_csv: str = "", window_s: float = 12.0) -> None:
        raw_words = [w.strip() for w in words_csv.split(",") if w.strip()]
        expanded: list[str] = []
        seen: set[str] = set()
        for word in raw_words:
            variants = [word]
            compact_word = re.sub(r"\s+", "", word).lower()
            if "小b" in compact_word:
                for alias in self._XIAOB_ALIASES:
                    variants.append(compact_word.replace("小b", alias))
            for variant in variants:
                key = re.sub(r"\s+", "", variant).lower()
                if key and key not in seen:
                    seen.add(key)
                    expanded.append(key)
        self.words = raw_words
        self.window_s = max(0.0, float(window_s))
        self._awake_until = 0.0
        self._sorted = sorted(expanded, key=len, reverse=True)

    @property
    def enabled(self) -> bool:
        return bool(self._sorted)

    def check(
        self,
        text: str,
        *,
        allow_bypass: bool = False,
        require_wake_for_stop: bool = False,
        now: float | None = None,
    ) -> tuple[bool, str, bool]:
        """Return (accepted, stripped_text, wake_only)."""
        if not self._sorted:
            return True, text, False
        ts = time.monotonic() if now is None else now
        if allow_bypass and not require_wake_for_stop and is_robot_stop_command(text):
            self._awake_until = ts + self.window_s
            return True, text, False

        cleaned = text.strip()
        compact_chars: list[str] = []
        orig_indices: list[int] = []
        for idx, ch in enumerate(cleaned):
            if not ch.isspace():
                compact_chars.append(ch.lower())
                orig_indices.append(idx)
        compact = "".join(compact_chars)

        for word in self._sorted:
            pos = compact.find(word)
            if pos >= 0:
                start_orig = orig_indices[pos]
                end_orig = orig_indices[pos + len(word) - 1] + 1
                rest = (cleaned[:start_orig] + cleaned[end_orig:]).strip(" ，。！？,.!?：:")
                self._awake_until = ts + self.window_s
                if not rest:
                    return True, "", True
                return True, rest, False

        if ts <= self._awake_until:
            self._awake_until = ts + self.window_s
            return True, cleaned, False
        return False, "", False


class EchoGuard:
    """Suppress ASR transcripts that match what the robot just spoke."""

    def __init__(self, window_s: float = 2.8) -> None:
        self.window_s = max(0.0, float(window_s))
        self._lock = threading.Lock()
        self._recent: list[tuple[str, float]] = []

    def record(self, text: str, *, now: float | None = None) -> None:
        normed = _norm(text)
        if len(normed) < 2:
            return
        ts = time.monotonic() if now is None else now
        with self._lock:
            self._recent.append((normed, ts))
            self._recent = [(t, s) for t, s in self._recent if ts - s <= max(self.window_s * 2, 10.0)][-12:]

    def is_echo(self, asr_text: str, *, now: float | None = None) -> bool:
        if is_robot_stop_command(asr_text):
            return False
        normed = _norm(asr_text)
        if len(normed) < 2:
            return False
        ts = time.monotonic() if now is None else now
        with self._lock:
            for spoken, spoken_ts in self._recent:
                if ts - spoken_ts > self.window_s:
                    continue
                if normed == spoken or (len(normed) >= 4 and normed in spoken):
                    return True
                overlap = sum(1 for ch in set(normed) if ch in spoken) / max(1, len(set(normed)))
                if len(normed) >= 5 and overlap >= 0.85 and abs(len(normed) - len(spoken)) <= 4:
                    return True
        return False


class PcmRmsTracker:
    """Track recent 16 kHz s16le chunk RMS for shout-gated stop checks."""

    def __init__(self, maxlen: int = 160) -> None:
        self._lock = threading.Lock()
        self._chunks: deque[tuple[float, float]] = deque(maxlen=maxlen)

    def push_pcm(self, chunk: bytes, *, now: float | None = None) -> float:
        if len(chunk) < 2:
            return 0.0
        usable = len(chunk) - (len(chunk) % 2)
        samples = np.frombuffer(chunk[:usable], dtype="<i2").astype(np.float32)
        rms = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0
        ts = time.monotonic() if now is None else now
        with self._lock:
            self._chunks.append((ts, rms))
        return rms

    def peak_rms(self, window_s: float = 3.0, *, now: float | None = None) -> float:
        ts = time.monotonic() if now is None else now
        cutoff = ts - window_s
        with self._lock:
            vals = [rms for t, rms in self._chunks if t >= cutoff and rms > 0.0]
        return max(vals) if vals else 0.0


def _speak_announcement(text: str, tts, audio_lock, echo_guard: EchoGuard) -> None:
    report("announce_start", text=text)
    with audio_lock:
        total = tts.speak(text, sys.stdout.buffer, use_cache=True)
    echo_guard.record(text)
    report("announce_end", text=text, bytes=total)


def is_filler_utterance(text: str) -> bool:
    """Ignore 1-character ASR fragments/fillers so they never trigger open LLM chat."""
    normed = _norm(text)
    if not normed:
        return True
    if len(normed) <= 1 and normed not in {"停"}:
        return True
    return normed in {"嗯", "啊", "呃", "哦", "哎", "那个", "这个", "就是", "然后"}


def main() -> None:
    root = os.environ.get("B70_VOICE_ASR_ROOT", ASR_ROOT)
    script = os.environ.get(
        "B70_VOICE_ASR_SCRIPT", f"{root}/robot_audio_backend.dialogue.py"
    )
    endpoint = os.environ.get(
        "B70_VOICE_LLM_URL", "http://127.0.0.1:18150/v1/chat/completions"
    )
    url = urlsplit(endpoint)
    if url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("B70 voice dialogue must use a local loopback endpoint")

    config_path = Path(
        os.environ.get(
            "B70_AGENT_CONFIG",
            str(Path(__file__).resolve().parent / "agent_config.json"),
        )
    )
    environment = os.environ.copy()
    environment.update(
        ROBOT_AUDIO_ROOT=root,
        ROBOT_AUDIO_REPLY_MODE="none",
        ROBOT_AUDIO_CONTINUOUS="1",
        ROBOT_AUDIO_TARGET=os.environ.get("B70_VOICE_TARGET", ""),
        ROBOT_AUDIO_MUST_CONTAIN="",
        ROBOT_AUDIO_SILENCE_SECONDS=os.environ.get(
            "B70_VOICE_SILENCE_SECONDS", "0.45"
        ),
        ROBOT_AUDIO_DENOISE=os.environ.get("B70_VOICE_DENOISE", "1"),
    )

    wake_gate = WakeGate(
        os.environ.get("B70_WAKE_WORDS", ""),
        float(os.environ.get("B70_WAKE_WINDOW_S", "12.0")),
    )
    stop_require_wake = os.environ.get(
        "B70_STOP_REQUIRE_WAKE", "1" if wake_gate.enabled else "0"
    ).strip() in {"1", "true", "yes", "on"}
    stop_min_rms = float(os.environ.get("B70_STOP_MIN_RMS", "0") or 0.0)
    echo_guard = EchoGuard(float(os.environ.get("B70_ECHO_WINDOW_S", "2.8")))
    rms_tracker = PcmRmsTracker()
    audio_lock = threading.RLock()
    stop_event = threading.Event()
    turn_queue: queue.Queue[dict | None] = queue.Queue()

    with subprocess.Popen(
        [sys.executable, script],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=environment,
    ) as process:
        assert process.stdin is not None
        asr_ready_event: dict = {}
        asr_ready = threading.Event()
        asr_error: list[str] = []

        def stdin_tee() -> None:
            try:
                while not stop_event.is_set():
                    chunk = sys.stdin.buffer.read(1024)
                    if not chunk:
                        break
                    rms_tracker.push_pcm(chunk)
                    process.stdin.write(chunk)
                    process.stdin.flush()
            except OSError:
                pass
            finally:
                try:
                    process.stdin.close()
                except OSError:
                    pass

        threading.Thread(target=stdin_tee, daemon=True).start()

        agent, memory, tts, config = build_agent(
            config_path,
            report,
            cfg_scale=float(os.environ["B70_VOICE_CFG_SCALE"])
            if "B70_VOICE_CFG_SCALE" in os.environ
            else None,
        )
        robot_api = getattr(agent, "robot_api", None)
        watcher = MissionWatcher(robot_api) if robot_api is not None else None

        def _is_stop_allowed(text: str, peak_rms: float) -> tuple[bool, str]:
            matched_stop = (
                is_strict_robot_stop_command(text, wake_gate.words or ("小B",))
                if stop_require_wake
                else is_robot_stop_command(text)
            )
            if not matched_stop:
                return False, "not_stop"
            if stop_min_rms > 0 and peak_rms < stop_min_rms:
                return False, "quiet"
            return True, "ok"

        def asr_reader() -> None:
            try:
                for event in iter_events(process):
                    name = event.get("event", "")
                    if name == "ready":
                        asr_ready_event.update(event)
                        asr_ready.set()
                    elif name == "partial":
                        text = str(event.get("text", ""))
                        report("asr_partial", text=text)
                        if (
                            text
                            and robot_api is not None
                            and robot_api.enabled
                            and is_strict_robot_stop_command(text, wake_gate.words or ("小B",))
                        ):
                            peak = rms_tracker.peak_rms(3.0)
                            if stop_min_rms <= 0 or peak >= stop_min_rms:
                                report("stop_preempt_partial", text=text, peak_rms=round(peak, 1))
                                threading.Thread(
                                    target=robot_api.stop_task,
                                    kwargs={"confirm_timeout": 1.0},
                                    daemon=True,
                                ).start()
                    elif name == "matched":
                        text = str(event.get("text", ""))
                        peak = rms_tracker.peak_rms(3.5)
                        event["peak_rms"] = round(peak, 1)
                        if text and echo_guard.is_echo(text):
                            report("echo_suppressed", text=text)
                            continue
                        stop_ok, stop_reason = _is_stop_allowed(text, peak)
                        if stop_reason == "quiet":
                            report(
                                "stop_ignored_quiet",
                                text=text,
                                peak_rms=round(peak, 1),
                                min_rms=stop_min_rms,
                            )
                            continue
                        if stop_ok and robot_api is not None and robot_api.enabled:
                            threading.Thread(
                                target=robot_api.stop_task,
                                kwargs={"confirm_timeout": 1.0},
                                daemon=True,
                            ).start()
                        turn_queue.put(event)
                    elif name == "error":
                        asr_error.append(str(event.get("message", "unknown error")))
                        break
            except Exception as exc:
                asr_error.append(f"{type(exc).__name__}: {exc}")
            finally:
                asr_ready.set()
                turn_queue.put(None)

        reader_thread = threading.Thread(target=asr_reader, daemon=True)
        reader_thread.start()

        if not asr_ready.wait(timeout=60) or asr_error:
            stop_event.set()
            raise RuntimeError(f"B70 ASR: {asr_error[0] if asr_error else 'did not become ready'}")

        prewarm_lines = [
            "欸，我在呢，慢慢说就好～",
            "不客气呀，能帮上你就好～",
            "欸？我没听清，再说一遍好不好～",
            "好的，不执行这个任务。",
            "我在，请说指令。",
            "华妃虽跋扈，终究也是深宫里的可怜人罢了。",
            "皇后表面端庄贤淑，心思却最是深沉不过。",
            "逆风如解意，容易莫摧残。",
            "怀客松赛场如深宫，咱们稳扎稳打，定能拔得头筹！",
            "本宫乃住在B70里的甄嬛，既能吟诗品茗，亦能替你红区取沙包。",
            "这进红区取危险品的福气，还是留给本宫的机械臂吧～",
            "收到，开始从黄区返回绿区并回起点。",
            "收到，开始底盘巡航一圈。",
        ]
        if robot_api is not None and robot_api.enabled:
            prewarm_lines.extend(
                [
                    "收到，已启动取沙包全流程。",
                    "已停止，机器人已停稳。",
                ]
            )
        else:
            prewarm_lines.extend(
                [
                    "我听到了，可我现在还递不了呢，对不起呀。",
                    "我还没有连接动作接口，不能执行这个动作。",
                ]
            )
        tts.prewarm(prewarm_lines)

        def mission_monitor() -> None:
            if watcher is None or not robot_api or not robot_api.enabled:
                return
            while not stop_event.is_set():
                try:
                    lines = watcher.poll()
                    for line in lines:
                        if stop_event.is_set():
                            break
                        _speak_announcement(line, tts, audio_lock, echo_guard)
                except Exception as exc:
                    report("mission_watch_error", message=f"{type(exc).__name__}: {exc}")
                interval = 0.8 if robot_api.is_busy() else 2.0
                stop_event.wait(interval)

        if robot_api is not None and robot_api.enabled:
            threading.Thread(target=mission_monitor, daemon=True).start()

        report(
            "ready",
            input_rate=16000,
            output_rate=24000,
            cfg_scale=tts.cfg_scale,
            agent="stable",
            continuous=True,
            skills=len(agent.skills),
            session_id=os.environ.get("B70_SESSION_ID", "default"),
            asr_silence_ms=asr_ready_event.get("silence_ms", 250),
            robot_api=bool(robot_api and robot_api.enabled),
            robot_guarded=bool(robot_api and robot_api.guarded),
            robot_dry_run=bool(robot_api and robot_api.dry_run),
            wake_words=wake_gate.words,
            stop_require_wake=stop_require_wake,
            stop_min_rms=stop_min_rms,
        )

        turn = 0
        try:
            while True:
                matched = turn_queue.get()
                if matched is None:
                    if asr_error:
                        raise RuntimeError(f"B70 ASR: {asr_error[0]}")
                    break
                raw_text = str(matched.get("text", ""))
                turn += 1
                report(
                    "asr_final",
                    turn=turn,
                    text=raw_text,
                    speech_end_sample=matched.get("speech_end_sample", 0),
                    source=matched.get("source", ""),
                    peak_rms=matched.get("peak_rms", 0.0),
                )
                if not raw_text:
                    report("turn_end", turn=turn, empty=True)
                    continue

                allow_stop_bypass = bool(
                    (robot_api is not None and robot_api.enabled)
                    or is_robot_stop_command(raw_text)
                )
                accepted, effective_text, wake_only = wake_gate.check(
                    raw_text,
                    allow_bypass=allow_stop_bypass,
                    require_wake_for_stop=stop_require_wake,
                )
                if not accepted:
                    report("wake_ignored", turn=turn, text=raw_text)
                    report("turn_end", turn=turn, ignored=True)
                    continue
                if wake_only:
                    _speak_announcement("我在，请说指令。", tts, audio_lock, echo_guard)
                    report("turn_end", turn=turn, wake_only=True)
                    continue
                if is_filler_utterance(effective_text):
                    report("filler_ignored", turn=turn, text=effective_text)
                    report("turn_end", turn=turn, ignored=True)
                    continue

                # Preserve "小B" inside strict stop utterances if stop_require_wake is enabled,
                # so StopRobotSkill matches even after WakeGate strips the prefix.
                if stop_require_wake and is_strict_robot_stop_command(
                    raw_text, wake_gate.words or ("小B",)
                ):
                    effective_text = raw_text

                # Hold audio_lock across the entire turn so background mission announcements
                # never interleave in the middle of a multi-chunk reply.
                with audio_lock:
                    respond(
                        effective_text,
                        agent,
                        memory,
                        tts,
                        audio_lock=audio_lock,
                        request_id=uuid.uuid4().hex,
                        on_spoken=echo_guard.record,
                        stop_require_wake=stop_require_wake,
                        wake_words=tuple(wake_gate.words or ("小B",)),
                    )
                report("turn_end", turn=turn)
        except RuntimeError as error:
            report("error", error_type=type(error).__name__, message=str(error))
        finally:
            stop_event.set()
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # report protocol-level failures, then exit non-zero
        report("error", error_type=type(error).__name__, message=str(error))
        raise SystemExit(1) from error
