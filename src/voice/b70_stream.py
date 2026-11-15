"""Streaming audio helpers for the B70 benchmark."""

from collections.abc import Iterator
from http.client import HTTPResponse
from typing import BinaryIO, Protocol
from urllib.parse import urlencode


class StreamChannel(Protocol):
    """The socket operations needed by the HTTP response parser."""

    def sendall(self, data: bytes) -> None: ...

    def makefile(self, mode: str) -> BinaryIO: ...


def stream_http_pcm(
    channel: StreamChannel,
    text: str,
    *,
    voice_id: str | None = None,
    instruction: str | None = None,
    cfg_scale: float = 1.0,
) -> Iterator[bytes]:
    """Request 24 kHz mono s16le PCM over an already authenticated channel."""
    fields = {"text": text, "cfg_scale": str(cfg_scale)}
    if voice_id:
        fields["voice_id"] = voice_id
    if instruction:
        fields["instruction"] = instruction
    elif not voice_id:
        fields["instruction"] = "用普通话自然清晰地说。"
    body = urlencode(fields).encode()
    headers = (
        "POST /v1/audio/speech HTTP/1.1\r\n"
        "Host: localhost\r\n"
        "Content-Type: application/x-www-form-urlencoded\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    channel.sendall(headers + body)
    response = HTTPResponse(channel)
    response.begin()
    if response.status != 200:
        raise RuntimeError(f"Breeze HTTP status {response.status}: {response.read(1024)!r}")
    assembler = PcmAssembler()
    while chunk := response.read(480):
        samples = assembler.push(chunk)
        if samples:
            yield samples
    assembler.finish()


class PcmAssembler:
    """Keep a trailing byte until its 16-bit PCM sample is complete."""

    def __init__(self) -> None:
        self._tail = b""

    def push(self, chunk: bytes) -> bytes:
        """Return only complete samples and save a possible trailing byte."""
        data = self._tail + chunk
        end = len(data) - len(data) % 2
        self._tail = data[end:]
        return data[:end]

    def finish(self) -> None:
        """Reject a stream truncated between the bytes of a sample."""
        if self._tail:
            raise ValueError("truncated 16-bit PCM sample")
