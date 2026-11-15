"""Small persistent memory: facts, recent turns, and keyword recall."""

from __future__ import annotations

import json
import time
from pathlib import Path


class MemoryStore:
    def __init__(self, path: Path, *, max_turns: int = 40, prompt_turns: int = 6) -> None:
        self.path = Path(path)
        self.max_turns = max_turns
        self.prompt_turns = prompt_turns
        self.data: dict = {"facts": {}, "turns": []}
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data.get("facts"), dict) or not isinstance(data.get("turns"), list):
                raise ValueError("bad memory shape")
            self.data = data
        except (OSError, ValueError, json.JSONDecodeError):
            self.data = {"facts": {}, "turns": []}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def remember(self, key: str, value: str) -> None:
        self.data["facts"][key] = value
        self.save()

    def fact(self, key: str, default: str = "") -> str:
        return str(self.data["facts"].get(key, default))

    def record(self, user: str, assistant: str) -> None:
        self.data["turns"].append(
            {"user": user, "assistant": assistant, "ts": int(time.time())}
        )
        self.data["turns"] = self.data["turns"][-self.max_turns:]
        self.save()

    def recent(self, limit: int | None = None) -> list[dict]:
        return self.data["turns"][-(limit or self.prompt_turns):]

    def facts_text(self) -> str:
        return "\n".join(f"- {key}：{value}" for key, value in self.data["facts"].items())

    def recent_text(self, limit: int | None = None) -> str:
        return "\n".join(
            f"用户：{turn['user']}\n小B：{turn['assistant']}"
            for turn in self.recent(limit)
        )

    def recall_text(self, query: str, limit: int = 3) -> str:
        query_chars = set(query)
        scored: list[tuple[int, dict]] = []
        for turn in self.data["turns"][:-1]:
            text = f"{turn['user']}{turn['assistant']}"
            score = len(query_chars & set(text))
            if score:
                scored.append((score, turn))
        scored.sort(key=lambda item: item[0], reverse=True)
        return "\n".join(
            f"用户：{turn['user']}\n小B：{turn['assistant']}"
            for _, turn in scored[:limit]
        )
