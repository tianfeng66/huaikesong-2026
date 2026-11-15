"""One streaming voice turn: ASR -> stable skill agent -> Breeze PCM."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

RELEASE = Path(__file__).resolve().parent.parent
if str(RELEASE) not in sys.path:
    sys.path.insert(0, str(RELEASE))

from agent.config import build_agent
from agent.core import Context
from agent.validator import echoes_history, validate
from dialogue_output import SpeechChunker

ASR_ROOT = "/root/breeze-b70-test/asr-robot"
REPORT_LOCK = threading.Lock()
TRUSTED_SOURCES = frozenset({"repeat", "robot_api", "robot_status"})


def report(event: str, **fields) -> None:
    payload = json.dumps(
        {"event": event, "monotonic_ns": time.monotonic_ns(), **fields},
        ensure_ascii=False,
    )
    with REPORT_LOCK:
        sys.stderr.buffer.write(payload.encode("utf-8") + b"\n")
        sys.stderr.buffer.flush()


def iter_events(process: subprocess.Popen):
    assert process.stderr is not None
    for line in process.stderr:
        yield json.loads(line)


def read_until(process: subprocess.Popen, wanted: str) -> dict:
    for event in iter_events(process):
        name = event.get("event", "")
        if name == wanted:
            return event
        if name == "error":
            raise RuntimeError(f"B70 ASR: {event.get('message', 'unknown error')}")
        if name == "partial":
            report("asr_partial", text=event.get("text", ""))
    raise RuntimeError(f"B70 ASR ended before {wanted}")


def speak_event(
    text: str,
    user_text: str,
    source: str,
    tts,
    *,
    use_cache: bool,
    audio_lock: threading.Lock | None = None,
) -> tuple[int, str]:
    error = "" if source in TRUSTED_SOURCES else validate(user_text, text)
    if error:
        report("validator_reject", text=text, reason=error, source=source)
        return 0, ""
    with audio_lock if audio_lock is not None else contextlib.nullcontext():
        total = tts.speak(text, sys.stdout.buffer, use_cache=use_cache)
    report("agent_text", text=text, source=source, cacheable=use_cache)
    return total, text


def respond(
    text: str,
    agent,
    memory,
    tts,
    *,
    audio_lock: threading.Lock | None = None,
    request_id: str = "",
    on_spoken=None,
    stop_require_wake: bool = False,
    wake_words: tuple[str, ...] = ("小B",),
) -> None:
    session_id = os.environ.get("B70_SESSION_ID", "default")
    ctx = Context(
        session_id=session_id,
        user_text=text,
        history=memory.recent(),
        facts=dict(memory.data.get("facts", {})),
        robot_api=getattr(agent, "robot_api", None),
        request_id=request_id or uuid.uuid4().hex,
        stop_require_wake=stop_require_wake,
        wake_words=wake_words,
    )
    chunker = SpeechChunker(16, first_max=4, later_max=24)
    spoken: list[str] = []
    total_bytes = 0
    final_source = ""
    had_llm = False
    chat_first = False
    chat_first_clause = True

    for event in agent.respond(text, ctx):
        if event.kind == "route":
            if event.source == "llm":
                had_llm = True
            report(
                "agent_route",
                skill=event.skill,
                source=event.source,
                score=round(event.score, 3),
                **event.data,
            )
            final_source = event.source
        elif event.kind == "text":
            bytes_sent, spoken_text = speak_event(
                event.text,
                text,
                event.source,
                tts,
                use_cache=bool(event.data.get("cacheable", True)),
                audio_lock=audio_lock,
            )
            total_bytes += bytes_sent
            if spoken_text:
                spoken.append(spoken_text)
                if on_spoken is not None:
                    on_spoken(spoken_text)
        elif event.kind == "delta":
            if not chat_first:
                report("chat_first_text", text=event.text)
                chat_first = True
            for part in chunker.push(event.text):
                error = validate(text, part)
                if not error and echoes_history(part, memory.recent(2), text):
                    error = "echo_history"
                if error:
                    report("validator_reject", text=part, reason=error, source="llm")
                    continue
                cfg = (
                    tts.first_cfg_scale
                    if chat_first_clause and tts.first_cfg_scale is not None
                    else None
                )
                with audio_lock if audio_lock is not None else contextlib.nullcontext():
                    total_bytes += tts.speak(
                        part, sys.stdout.buffer, use_cache=False, cfg_scale=cfg
                    )
                chat_first_clause = False
                report("agent_text", text=part, source="llm", cacheable=False)
                spoken.append(part)
                if on_spoken is not None:
                    on_spoken(part)
        elif event.kind == "done":
            final_source = event.source or final_source
            for part in chunker.finish():
                error = validate(text, part)
                if not error and echoes_history(part, memory.recent(2), text):
                    error = "echo_history"
                if error:
                    report("validator_reject", text=part, reason=error, source="llm")
                    continue
                cfg = (
                    tts.first_cfg_scale
                    if chat_first_clause and tts.first_cfg_scale is not None
                    else None
                )
                with audio_lock if audio_lock is not None else contextlib.nullcontext():
                    total_bytes += tts.speak(
                        part, sys.stdout.buffer, use_cache=False, cfg_scale=cfg
                    )
                chat_first_clause = False
                report("agent_text", text=part, source="llm", cacheable=False)
                spoken.append(part)
                if on_spoken is not None:
                    on_spoken(part)
        elif event.kind == "error":
            report("agent_error", message=event.text, source=event.source)

    if not spoken:
        if any(word in text for word in ("递", "拿", "送", "抓", "放")):
            fallback = "我听到了，可我现在还递不了呢，对不起呀。"
        elif had_llm:
            fallback = "唔……这个我还没想好，换个小问题问我好不好？"
        else:
            fallback = "欸？我没听清，再说一遍好不好～"
        with audio_lock if audio_lock is not None else contextlib.nullcontext():
            total_bytes += tts.speak(fallback, sys.stdout.buffer, use_cache=True)
        spoken.append(fallback)
        if on_spoken is not None:
            on_spoken(fallback)
        final_source = "fallback"

    report(
        "reply_complete",
        text="".join(spoken),
        bytes=total_bytes,
        source=final_source or "unknown",
        sentence_limited=False,
    )


def main() -> None:
    root = os.environ.get("B70_VOICE_ASR_ROOT", ASR_ROOT)
    script = os.environ.get(
        "B70_VOICE_ASR_SCRIPT", f"{root}/robot_audio_backend.dialogue.py"
    )
    endpoint = os.environ.get(
        "B70_VOICE_LLM_URL", "http://127.0.0.1:18139/v1/chat/completions"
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
        ROBOT_AUDIO_TARGET=os.environ.get("B70_VOICE_TARGET", ""),
        ROBOT_AUDIO_MUST_CONTAIN="",
        ROBOT_AUDIO_SILENCE_SECONDS=os.environ.get(
            "B70_VOICE_SILENCE_SECONDS", "0.25"
        ),
        ROBOT_AUDIO_DENOISE=os.environ.get("B70_VOICE_DENOISE", "both"),
    )

    with subprocess.Popen(
        [sys.executable, script],
        stdin=sys.stdin.buffer,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=environment,
    ) as process:
        asr_ready = read_until(process, "ready")
        agent, memory, tts, config = build_agent(
            config_path,
            report,
            cfg_scale=float(os.environ["B70_VOICE_CFG_SCALE"])
            if "B70_VOICE_CFG_SCALE" in os.environ
            else None,
        )
        tts.prewarm(
            [
                "我听到了，可我现在还递不了呢，对不起呀。",
                "我还没有连接动作接口，不能执行这个动作。",
                "欸，我在呢，慢慢说就好～",
                "不客气呀，能帮上你就好～",
                "欸？我没听清，再说一遍好不好～",
            ]
        )
        report(
            "ready",
            input_rate=16000,
            output_rate=24000,
            cfg_scale=tts.cfg_scale,
            agent="stable",
            skills=len(agent.skills),
            session_id=os.environ.get("B70_SESSION_ID", "default"),
            asr_silence_ms=asr_ready.get("silence_ms", 250),
        )
        matched = read_until(process, "matched")
        report(
            "asr_final",
            text=matched.get("text", ""),
            speech_end_sample=matched.get("speech_end_sample", 0),
            source=matched.get("source", ""),
        )
        if process.wait(timeout=10) != 0:
            raise RuntimeError("B70 ASR process exited unsuccessfully")

    text = matched.get("text", "")
    if not text:
        raise RuntimeError("No utterance was recognized")
    respond(text, agent, memory, tts)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # report protocol-level failures, then exit non-zero
        report("error", error_type=type(error).__name__, message=str(error))
        raise SystemExit(1) from error
