"""PC microphone/speaker client for the persistent B70 voice service.

The PC only captures and plays audio; ASR, agent, robot API, LLM and TTS stay on B70.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
import threading
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import paramiko
import sounddevice as sd
import soxr

HOST = os.environ.get("B70_HOST", "192.168.31.214")
RELEASE = "/root/breeze-b70-test/server-voice/release-20261115"
INPUT_RATE = 16000


def build_remote_command(
    *,
    persona: str = "stable",
    robot_api: str = "auto",
    guarded: bool = True,
    dry_run: bool = False,
    wake_words: str = "",
    wake_window: float = 12.0,
    silence_seconds: float = 0.30,
    stop_min_rms: float = 0.0,
    stop_require_wake: bool = True,
    ui_url: str = "http://127.0.0.1:18790",
) -> str:
    if persona == "zhenhuan":
        cfg = f"{RELEASE}/agent/agent_config_zhenhuan.json"
        llm_url = "http://127.0.0.1:18150/v1/chat/completions"
    else:
        cfg = f"{RELEASE}/agent/agent_config.json"
        llm_url = "http://127.0.0.1:18139/v1/chat/completions"

    env_parts = [
        f"B70_AGENT_CONFIG={shlex.quote(cfg)}",
        f"B70_VOICE_LLM_URL={shlex.quote(llm_url)}",
        "B70_SESSION_ID=pc-loop",
        f"B70_UI_URL={shlex.quote(ui_url)}",
        f"B70_ROBOT_GUARDED={'1' if guarded else '0'}",
        f"B70_VOICE_SILENCE_SECONDS={float(silence_seconds):.2f}",
        f"B70_STOP_REQUIRE_WAKE={'1' if stop_require_wake else '0'}",
    ]
    if stop_min_rms > 0:
        env_parts.append(f"B70_STOP_MIN_RMS={float(stop_min_rms):.1f}")
    if robot_api == "on":
        env_parts.append("B70_ROBOT_API=1")
    elif robot_api == "off":
        env_parts.append("B70_ROBOT_API=0")
    if dry_run:
        env_parts.append("B70_ROBOT_DRY_RUN=1")
    if wake_words.strip():
        env_parts.append(f"B70_WAKE_WORDS={shlex.quote(wake_words.strip())}")
        env_parts.append(f"B70_WAKE_WINDOW_S={float(wake_window)}")

    cleanup = (
        "pkill -f '[s]erver_voice_service.py' || true; "
        "pkill -f '[r]obot_audio_backend.dialogue.py' || true; "
    )
    return f"{cleanup}cd {RELEASE} && {' '.join(env_parts)} {RELEASE}/server_voice_service.sh"


class State:
    def __init__(self) -> None:
        self.ready = threading.Event()
        self.turn_end = threading.Event()
        self.stop = threading.Event()
        self.disconnected = threading.Event()
        self.lock = threading.Lock()
        self.asr: dict = {}
        self.first: dict = {}
        self.reply: dict = {}
        self.route: dict = {}
        self.events: list[dict] = []
        self._playing_until: float = 0.0
        self._writing_audio: bool = False

    def is_playing(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        with self.lock:
            return self._writing_audio or ts < self._playing_until

    def begin_audio_write(self, max_hold_s: float = 15.0) -> None:
        with self.lock:
            self._writing_audio = True
            self._playing_until = max(self._playing_until, time.monotonic() + max_hold_s)

    def end_audio_write(self, tail_s: float = 0.45) -> None:
        with self.lock:
            self._writing_audio = False
            self._playing_until = time.monotonic() + tail_s

    def hold_playing(self, duration_s: float = 2.0) -> None:
        with self.lock:
            self._playing_until = max(self._playing_until, time.monotonic() + duration_s)

    def on_playback_event_end(self, tail_s: float = 0.55) -> None:
        with self.lock:
            if not self._writing_audio:
                self._playing_until = min(self._playing_until, time.monotonic() + tail_s)


def stderr_reader(
    channel: paramiko.Channel, state: State, log_path: Path | None = None
) -> None:
    log = log_path.open("a", encoding="utf-8") if log_path else None
    buffer = b""
    try:
        while not state.stop.is_set():
            try:
                if channel.recv_stderr_ready():
                    data = channel.recv_stderr(65536)
                    if not data:
                        break
                    buffer += data
                    while b"\n" in buffer:
                        line, _, buffer = buffer.partition(b"\n")
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        name = event.get("event", "")
                        line_text = json.dumps(event, ensure_ascii=False)
                        print(line_text, flush=True)
                        if log is not None:
                            log.write(line_text + "\n")
                            log.flush()
                        with state.lock:
                            state.events.append(event)
                            if name == "ready":
                                state.ready.set()
                            elif name in {"turn_end", "announce_end"}:
                                if name == "turn_end":
                                    state.turn_end.set()
                                if not state._writing_audio:
                                    state._playing_until = min(state._playing_until, time.monotonic() + 0.55)
                            elif name == "announce_start":
                                state._playing_until = max(state._playing_until, time.monotonic() + 3.0)
                            elif name == "asr_final":
                                state.asr = event
                            elif name == "first_pcm":
                                if not state.first:
                                    state.first = event
                            elif name == "reply_complete":
                                state.reply = event
                            elif name == "agent_route":
                                state.route = event
                            elif name == "wake_ignored":
                                print(f"[未唤醒，忽略] {event.get('text', '')!r}（请带上“小B”）", flush=True)
                            elif name == "stop_ignored_quiet":
                                print(
                                    f"[音量不够，未停机] {event.get('text', '')!r} "
                                    f"(peak_rms={event.get('peak_rms')} < min_rms={event.get('min_rms')})",
                                    flush=True,
                                )
                elif channel.closed or channel.exit_status_ready():
                    if not channel.recv_stderr_ready():
                        print("[client] stderr channel closed", flush=True)
                        break
                else:
                    time.sleep(0.005)
            except Exception as exc:
                print(f"[client] stderr_reader error: {exc}", flush=True)
                break
    finally:
        state.disconnected.set()
        if log is not None:
            log.close()


def resolve_audio_devices(
    headset: str,
    input_device: int,
    output_device: int,
    preferred_api: str = "MME",
) -> tuple[int, int]:
    """Resolve input/output device indices by headset name substring when requested."""
    if not headset.strip():
        return input_device, output_device
    needle = headset.strip().lower()
    devices = sd.query_devices()

    def pick(is_input: bool, fallback: int) -> int:
        candidates: list[tuple[int, int]] = []
        for idx, dev in enumerate(devices):
            name = str(dev.get("name", ""))
            if needle not in name.lower():
                continue
            ch = int(dev.get("max_input_channels" if is_input else "max_output_channels", 0))
            if ch <= 0:
                continue
            ha = str(sd.query_hostapis(dev["hostapi"])["name"])
            if "WDM-KS" in ha:
                continue  # PortAudio WDM-KS does not support blocking stream read/write
            prio = 0 if preferred_api.lower() in ha.lower() else (1 if "WASAPI" in ha else 2)
            candidates.append((prio, idx))
        if not candidates:
            raise SystemExit(f"No usable {'input' if is_input else 'output'} audio device matching {headset!r}")
        candidates.sort()
        return candidates[0][1]

    return pick(True, input_device), pick(False, output_device)


def device_samplerate(device_idx: int, requested_rate: int, fallback: int) -> int:
    if requested_rate and requested_rate > 0:
        return int(requested_rate)
    try:
        info = sd.query_devices(device_idx)
        sr = int(round(float(info.get("default_samplerate") or 0)))
        if sr > 0:
            return sr
    except Exception:
        pass
    return fallback


def stdout_reader(
    channel: paramiko.Channel,
    state: State,
    output_device: int,
    output_rate: int,
    save_path: Path | None = None,
) -> None:
    resampler = (
        None
        if output_rate == 24000
        else soxr.ResampleStream(24000, output_rate, 1, dtype="float32", quality="LQ")
    )
    saved = wave.open(str(save_path), "wb") if save_path else None
    if saved is not None:
        saved.setnchannels(1)
        saved.setsampwidth(2)
        saved.setframerate(24000)

    def open_speaker() -> sd.OutputStream:
        spk = sd.OutputStream(
            samplerate=output_rate,
            channels=1,
            dtype="float32",
            device=output_device,
            latency="high",
        )
        spk.start()
        return spk

    speaker: sd.OutputStream | None = None
    try:
        speaker = open_speaker()
        while not state.stop.is_set():
            try:
                if channel.recv_ready():
                    data = channel.recv(65536)
                    if not data:
                        break
                    if saved is not None:
                        saved.writeframes(data)
                    samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
                    converted = samples if resampler is None else resampler.resample_chunk(samples, last=False)
                    if len(converted):
                        arr = converted.reshape(-1, 1)
                        state.begin_audio_write()
                        try:
                            for off in range(0, len(arr), 2048):
                                chunk = arr[off:off + 2048]
                                try:
                                    speaker.write(chunk)
                                except sd.PortAudioError as pa_err:
                                    print(f"[client] speaker reopen after {pa_err}", flush=True)
                                    try:
                                        speaker.abort()
                                        speaker.close()
                                    except Exception:
                                        pass
                                    speaker = open_speaker()
                                    speaker.write(chunk)
                        finally:
                            state.end_audio_write(0.45)
                elif channel.closed or channel.exit_status_ready():
                    if not channel.recv_ready():
                        print("[client] stdout channel closed", flush=True)
                        break
                else:
                    time.sleep(0.005)
            except Exception as exc:
                print(f"[client] stdout_reader error: {exc}", flush=True)
                break
    finally:
        state.disconnected.set()
        if speaker is not None:
            try:
                speaker.stop()
                speaker.close()
            except Exception:
                pass
        if saved is not None:
            saved.close()


def send_wav(channel: paramiko.Channel, path: Path) -> None:
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        data = wav.readframes(wav.getnframes())
    if width != 2:
        raise ValueError(f"{path}: only 16-bit PCM is supported")
    samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != INPUT_RATE:
        samples = soxr.resample(samples, rate, INPUT_RATE, quality="HQ")
    pcm = (np.clip(samples, -1, 0.999969) * 32768).astype("<i2").tobytes()
    started = time.monotonic()
    for offset in range(0, len(pcm), 1024):
        due = started + (offset // 2) / INPUT_RATE
        remaining = due - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        channel.sendall(pcm[offset:offset + 1024])
    silence = b"\x00" * 1024
    for _ in range(int(0.8 / 0.032)):
        channel.sendall(silence)
        time.sleep(0.032)


def play_fixture(path: Path, output_device: int, output_rate: int) -> None:
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        channels = wav.getnchannels()
        data = wav.readframes(wav.getnframes())
    samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != output_rate:
        samples = soxr.resample(samples, rate, output_rate, quality="HQ")
    with sd.OutputStream(
        samplerate=output_rate,
        channels=1,
        dtype="float32",
        device=output_device,
        latency="low",
    ) as speaker:
        speaker.write(samples.reshape(-1, 1))


def mic_loop(
    channel: paramiko.Channel,
    state: State,
    input_device: int,
    input_rate: int,
    seconds: float,
) -> None:
    resampler = (
        None
        if input_rate == INPUT_RATE
        else soxr.ResampleStream(input_rate, INPUT_RATE, 1, dtype="float32", quality="LQ")
    )
    block = max(256, int(round(input_rate * 0.032)))
    with sd.InputStream(
        samplerate=input_rate,
        channels=1,
        dtype="float32",
        device=input_device,
        blocksize=block,
        latency="high",
    ) as microphone:
        started = time.monotonic()
        while not state.stop.is_set() and not state.disconnected.is_set():
            if seconds > 0 and time.monotonic() - started >= seconds:
                break
            data, overflow = microphone.read(block)
            samples = data.reshape(-1).astype(np.float32)
            if state.is_playing():
                samples = np.zeros_like(samples)
            converted = samples if resampler is None else resampler.resample_chunk(samples, last=False)
            pcm = (np.clip(converted, -1, 0.999969) * 32768).astype("<i2").tobytes()
            if pcm:
                try:
                    channel.sendall(pcm)
                except Exception:
                    state.disconnected.set()
                    break
            if overflow:
                print("[client] microphone overflow", flush=True)


def summary(state: State, number: int) -> None:
    with state.lock:
        asr = state.asr.get("monotonic_ns")
        first = state.first.get("monotonic_ns")
        reply = state.reply.get("monotonic_ns")
        print(
            f"[turn {number}] asr={state.asr.get('text', '')!r} "
            f"route={state.route.get('skill', '')}/{state.route.get('source', '')} "
            f"reply={state.reply.get('text', '')!r} "
            f"asr_to_first_pcm_ms={round((first - asr) / 1e6, 1) if asr and first else None} "
            f"asr_to_reply_complete_ms={round((reply - asr) / 1e6, 1) if asr and reply else None}",
            flush=True,
        )


def run_session(
    args: argparse.Namespace,
    password: str,
    remote_command: str,
    save_path: Path | None,
    log_path: Path | None,
) -> bool:
    """Run one SSH voice session. Returns True when ended normally, False on drop."""
    state = State()
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=password, timeout=10)
    transport = client.get_transport()
    if transport is not None:
        transport.set_keepalive(5)
    channel = transport.open_session()
    channel.settimeout(0.1)
    channel.exec_command(remote_command)

    threading.Thread(
        target=stderr_reader, args=(channel, state, log_path), daemon=True
    ).start()
    threading.Thread(
        target=stdout_reader,
        args=(channel, state, args.output_device, args.output_rate, save_path),
        daemon=True,
    ).start()

    if not state.ready.wait(90):
        state.stop.set()
        channel.close()
        client.close()
        raise RuntimeError("B70 voice service did not become ready")

    if args.mic:
        try:
            import winsound

            winsound.Beep(880, 250)
        except Exception:
            pass

    try:
        if args.wav:
            for number, path in enumerate((Path(p) for p in args.wav), 1):
                state.turn_end.clear()
                with state.lock:
                    state.asr.clear()
                    state.first.clear()
                    state.reply.clear()
                    state.route.clear()
                send_wav(channel, path)
                if not state.turn_end.wait(args.timeout):
                    print(f"[turn {number}] TIMEOUT", flush=True)
                    return False
                summary(state, number)
                time.sleep(0.5)
            return True
        if args.mic:
            if args.play_fixture:
                threading.Thread(
                    target=play_fixture,
                    args=(Path(args.play_fixture), args.output_device, args.output_rate),
                    daemon=True,
                ).start()
            mic_loop(channel, state, args.input_device, args.input_rate, 0.0 if args.daemon else args.seconds)
            return not state.disconnected.is_set()
        raise SystemExit("pass --wav FILE (repeatable), --mic, or --daemon")
    finally:
        state.stop.set()
        time.sleep(0.3)
        try:
            channel.close()
        except Exception:
            pass
        try:
            client.close()
        except Exception:
            pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wav", action="append", default=[])
    parser.add_argument("--mic", action="store_true")
    parser.add_argument("--daemon", action="store_true", help="keep listening and auto-reconnect on drop")
    parser.add_argument("--play-fixture", default="")
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--input-device", type=int, default=15)
    parser.add_argument("--output-device", type=int, default=12)
    parser.add_argument("--headset", default="", help="auto-select input/output device by name substring, e.g. 'EDIFIER W820NB'")
    parser.add_argument("--hostapi", default="MME", help="preferred audio host API when using --headset (default: MME)")
    parser.add_argument("--input-rate", type=int, default=0, help="0 = auto-detect from input device")
    parser.add_argument("--output-rate", type=int, default=0, help="0 = auto-detect from output device")
    parser.add_argument("--save-audio", action="store_true")
    parser.add_argument("--log", action="store_true")
    parser.add_argument("--persona", choices=("stable", "zhenhuan"), default="stable")
    parser.add_argument("--robot-api", choices=("auto", "on", "off"), default="auto")
    parser.add_argument("--dry-run", action="store_true", help="validate intent and panel connection without actuating")
    parser.add_argument("--no-guarded", action="store_true", help="send guarded=false (panel will refuse motion)")
    parser.add_argument("--wake-word", default="", help="comma-separated wake words, e.g. '你好小B,小B'")
    parser.add_argument("--wake-window", type=float, default=12.0)
    parser.add_argument("--silence-seconds", type=float, default=0.30, help="VAD end-of-utterance silence threshold")
    parser.add_argument("--stop-min-rms", type=float, default=900.0, help="minimum 16kHz s16le peak RMS required for shout-to-stop (0=disable)")
    parser.add_argument("--no-strict-stop", action="store_true", help="allow stop commands without wake word")
    parser.add_argument("--ui-url", default="http://127.0.0.1:18790")
    args = parser.parse_args()

    if args.daemon:
        args.mic = True

    args.input_device, args.output_device = resolve_audio_devices(
        args.headset, args.input_device, args.output_device, args.hostapi
    )
    args.input_rate = device_samplerate(args.input_device, args.input_rate, 48000)
    args.output_rate = device_samplerate(args.output_device, args.output_rate, 48000)
    in_name = sd.query_devices(args.input_device)["name"]
    out_name = sd.query_devices(args.output_device)["name"]
    print(
        f"[client] audio in=#{args.input_device} ({in_name}, {args.input_rate} Hz) "
        f"out=#{args.output_device} ({out_name}, {args.output_rate} Hz)",
        flush=True,
    )

    password = os.environ.get("B70_PASSWORD")
    if not password:
        raise SystemExit("set B70_PASSWORD in the environment")

    remote_command = build_remote_command(
        persona=args.persona,
        robot_api=args.robot_api,
        guarded=not args.no_guarded,
        dry_run=args.dry_run,
        wake_words=args.wake_word,
        wake_window=args.wake_window,
        silence_seconds=args.silence_seconds,
        stop_min_rms=args.stop_min_rms,
        stop_require_wake=not args.no_strict_stop,
        ui_url=args.ui_url,
    )

    output_dir = Path(__file__).resolve().parent / "pc_voice_results"
    save_path = log_path = None
    if args.save_audio or args.log:
        output_dir.mkdir(exist_ok=True)
        stem = output_dir / ("session_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
        if args.save_audio:
            save_path = stem.with_suffix(".wav")
            print(f"[client] saving reply PCM to {save_path}", flush=True)
        if args.log:
            log_path = stem.with_suffix(".jsonl")
            print(f"[client] saving events to {log_path}", flush=True)

    backoff = 1.0
    while True:
        try:
            clean = run_session(args, password, remote_command, save_path, log_path)
            if clean or not args.daemon:
                break
            print(f"[client] connection dropped; reconnecting in {backoff:.0f}s (discarding old audio)...", flush=True)
        except KeyboardInterrupt:
            print("\n[client] stopped by user", flush=True)
            break
        except Exception as exc:
            if not args.daemon:
                raise
            print(f"[client] session error ({exc}); reconnecting in {backoff:.0f}s...", flush=True)
        time.sleep(backoff)
        backoff = min(backoff * 2, 10.0)


if __name__ == "__main__":
    main()
