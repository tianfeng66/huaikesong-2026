"""OpenAI-compatible streaming chat adapter with reasoning filtering."""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx2

from .persona import build_system_prompt


class ChatError(RuntimeError):
    """The local chat service did not return usable text."""


class ReasoningFilter:
    """Remove think blocks; drop text before an orphan closing tag."""

    def __init__(self) -> None:
        self.pending = ""
        self.inside = False
        self.suspect = False

    def push(self, text: str) -> str:
        self.pending += text
        output: list[str] = []
        while self.pending:
            if self.inside:
                end = self.pending.find("</think>")
                if end < 0:
                    self.pending = ""
                    break
                self.pending = self.pending[end + len("</think>"):]
                self.inside = False
                continue

            open_at = self.pending.find("<think>")
            close_at = self.pending.find("</think>")
            if close_at >= 0 and (open_at < 0 or close_at < open_at):
                self.suspect = True
                self.pending = self.pending[close_at + len("</think>"):]
                continue
            if open_at >= 0:
                output.append(self.pending[:open_at])
                self.pending = self.pending[open_at + len("<think>"):]
                self.inside = True
                continue

            markers = ("<think>", "</think>")
            suffix = max(
                (
                    n
                    for marker in markers
                    for n in range(1, min(len(marker), len(self.pending)) + 1)
                    if self.pending.endswith(marker[:n])
                ),
                default=0,
            )
            output.append(self.pending[:-suffix] if suffix else self.pending)
            self.pending = self.pending[-suffix:] if suffix else ""
            break
        return "".join(output)

    def finish(self) -> str:
        output, self.pending = self.pending, ""
        return output


class ChatClient:
    def __init__(
        self,
        endpoint: str,
        model: str,
        memory,
        *,
        temperature: float = 0.6,
        top_p: float = 0.9,
        max_tokens: int = 48,
        repeat_penalty: float = 1.1,
        persona: str | None = None,
    ) -> None:
        self.endpoint = endpoint
        self.model = model
        self.memory = memory
        self.temperature = temperature
        self.top_p = top_p
        self.max_tokens = max_tokens
        self.repeat_penalty = repeat_penalty
        self.persona = persona
        self.client = httpx2.Client(
            timeout=httpx2.Timeout(30, connect=5),
            trust_env=False,
        )

    def stream(self, user_text: str, ctx) -> Iterator[str]:
        system = build_system_prompt(self.memory, user_text, self.persona)
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_text},
            ],
            "stream": True,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "repeat_penalty": self.repeat_penalty,
            "repeat_last_n": 64,
            "cache_prompt": True,
            "stop": ["\n\n", "用户：", "<|"],
        }
        thought = ReasoningFilter()
        visible = False
        try:
            with self.client.stream("POST", self.endpoint, json=body) as response:
                if response.status_code != 200:
                    raise ChatError(f"chat status {response.status_code}")
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data in {"", "[DONE]"}:
                        continue
                    event = json.loads(data)
                    choices = event.get("choices", [])
                    if not choices:
                        continue
                    fragment = thought.push(
                        choices[0].get("delta", {}).get("content") or ""
                    )
                    if fragment:
                        visible = True
                        yield fragment
            tail = thought.finish()
            if tail:
                visible = True
                yield tail
        except (json.JSONDecodeError, httpx2.HTTPError) as exc:
            raise ChatError(f"chat stream failed ({type(exc).__name__})") from exc
        if not visible:
            raise ChatError("chat returned no visible text")
