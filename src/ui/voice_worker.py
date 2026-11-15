#!/usr/bin/env python3
"""Speech for the Adam page, using the models the voice teammate deployed on B70 (read-only use, nothing of his is modified).
  voice_worker.py asr  < audio.wav(16 kHz mono 16-bit)   -> prints the recognised text   (sherpa-onnx streaming Zipformer, CPU)
  voice_worker.py tts "要说的话" > out.wav                 -> 24 kHz mono wav              (Breeze TTS 2 server on 127.0.0.1:18137)"""
import io, json, os, socket, sys, wave
V = "/root/breeze-b70-test"
sys.path[:0] = [V + "/asr-robot/b70_asr_linux_pkgs", V + "/server-voice/release-20261115", V + "/asr-robot"]


def asr():
    import numpy as np, sherpa_onnx
    w = wave.open(io.BytesIO(sys.stdin.buffer.read()))
    assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2, "need 16 kHz mono 16-bit wav"
    a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    r = sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=V + "/asr-robot/asr_zh/tokens.txt", encoder=V + "/asr-robot/asr_zh/encoder-epoch-99-avg-1.int8.onnx",
        decoder=V + "/asr-robot/asr_zh/decoder-epoch-99-avg-1.onnx", joiner=V + "/asr-robot/asr_zh/joiner-epoch-99-avg-1.int8.onnx",
        num_threads=4, enable_endpoint_detection=False)
    s = r.create_stream(); s.accept_waveform(16000, a); s.accept_waveform(16000, np.zeros(8000, dtype=np.float32)); s.input_finished()
    while r.is_ready(s): r.decode_stream(s)
    print(r.get_result(s).strip())


def tts(text):
    from b70_stream import stream_http_pcm
    cfg = json.load(open(V + "/server-voice/release-20261115/agent/agent_config.json"))["tts"]
    pcm = bytearray()
    with socket.create_connection((cfg.get("host", "127.0.0.1"), int(cfg.get("port", 18137))), timeout=30) as ch:
        for part in stream_http_pcm(ch, text, voice_id=cfg["voice_id"], instruction=cfg.get("instruction", ""), cfg_scale=float(cfg.get("first_cfg_scale") or 1.0)):
            pcm.extend(part)
    out = io.BytesIO(); w = wave.open(out, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(bytes(pcm)); w.close()
    sys.stdout.buffer.write(out.getvalue())


if __name__ == "__main__":
    asr() if sys.argv[1] == "asr" else tts(sys.argv[2])
