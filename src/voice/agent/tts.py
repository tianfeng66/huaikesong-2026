"""Breeze TTS adapter with an exact-text PCM cache for functional skills."""

from __future__ import annotations

import hashlib
import json
import os
import socket
from pathlib import Path
from typing import BinaryIO

import numpy as np

from b70_stream import stream_http_pcm

ACTIVE_RMS = 256


class BreezeTts:
    def __init__(
        self,
        host: str,
        port: int,
        voice_id: str,
        instruction: str,
        cfg_scale: float,
        cache_dir: Path,
        report,
        first_cfg_scale: float | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.voice_id = voice_id
        self.instruction = instruction
        self.cfg_scale = cfg_scale
        self.first_cfg_scale = first_cfg_scale
        self.cache_dir = Path(cache_dir)
        self.report = report
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _key(self, text: str, cfg_scale: float) -> str:
        spec = json.dumps(
            {
                "text": text,
                "voice": self.voice_id,
                "instruction": self.instruction,
                "cfg": cfg_scale,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(spec.encode("utf-8")).hexdigest()

    def synthesize(self, text: str, cfg_scale: float):
        with socket.create_connection((self.host, self.port), timeout=30) as channel:
            yield from stream_http_pcm(
                channel,
                text,
                voice_id=self.voice_id,
                instruction=self.instruction,
                cfg_scale=cfg_scale,
            )

    def _report_active(self, pcm: bytes, *, cached: bool = False) -> None:
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        if len(samples) and float(np.sqrt(np.mean(samples * samples))) >= ACTIVE_RMS:
            self.report("first_active_pcm", threshold_rms=ACTIVE_RMS, cached=cached)

    def speak(
        self,
        text: str,
        sink: BinaryIO,
        *,
        use_cache: bool = True,
        cfg_scale: float | None = None,
    ) -> int:
        cfg = self.cfg_scale if cfg_scale is None else cfg_scale
        key = self._key(text, cfg)
        cached = self.cache_dir / f"{key}.pcm"
        self.report(
            "tts_request",
            text=text,
            cfg_scale=cfg,
            cached=bool(use_cache and cached.is_file()),
        )
        if use_cache and cached.is_file():
            data = cached.read_bytes()
            if data and len(data) % 2 == 0:
                sink.write(data)
                sink.flush()
                self.report("tts_cache_hit", text=text, bytes=len(data))
                self.report("first_pcm", bytes=min(len(data), 480), cached=True)
                self._report_active(data[:480], cached=True)
                return len(data)

        total = 0
        buffer = bytearray()
        active_reported = False
        for pcm in self.synthesize(text, cfg):
            sink.write(pcm)
            sink.flush()
            buffer.extend(pcm)
            if not total:
                self.report("first_pcm", bytes=len(pcm))
            total += len(pcm)
            if not active_reported:
                samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
                if len(samples) and float(np.sqrt(np.mean(samples * samples))) >= ACTIVE_RMS:
                    self.report("first_active_pcm", threshold_rms=ACTIVE_RMS)
                    active_reported = True

        if use_cache and buffer and len(buffer) % 2 == 0:
            tmp = cached.with_suffix(".tmp")
            tmp.write_bytes(bytes(buffer))
            tmp.replace(cached)
        return total

    def prewarm(self, texts: list[str]) -> None:
        for text in texts:
            if (
                self.cache_dir / f"{self._key(text, self.cfg_scale)}.pcm"
            ).is_file():
                continue
            try:
                with open(os.devnull, "wb") as sink:
                    self.speak(text, sink)
                self.report("tts_prewarmed", text=text)
            except Exception as exc:
                self.report(
                    "tts_prewarm_error",
                    text=text,
                    message=f"{type(exc).__name__}: {exc}",
                )
