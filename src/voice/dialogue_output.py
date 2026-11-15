"""Accumulate genuine model output into short, speakable text chunks."""

from typing import Final

BOUNDARIES: Final = frozenset("，。！？；、,.!?;\n")


class SpeechChunker:
    """Release a clause as soon as possible without inventing any words."""

    def __init__(
        self,
        maximum: int = 16,
        first_max: int | None = None,
        later_max: int | None = None,
    ) -> None:
        self.first_max = first_max or maximum
        self.later_max = later_max or maximum
        self.released = 0
        self.pending = ""

    def _limit(self) -> int:
        return self.first_max if self.released == 0 else self.later_max

    def push(self, fragment: str) -> list[str]:
        self.pending += fragment
        chunks: list[str] = []
        while self.pending:
            limit = min(len(self.pending), self._limit())
            end = next(
                (i + 1 for i, ch in enumerate(self.pending[:limit]) if ch in BOUNDARIES),
                0,
            )
            if not end and len(self.pending) >= self._limit():
                end = self._limit()
            if not end:
                break
            part, self.pending = self.pending[:end].strip(), self.pending[end:]
            if part:
                chunks.append(part)
                self.released += 1
        return chunks

    def finish(self) -> list[str]:
        part, self.pending = self.pending.strip(), ""
        return [part] if part else []
