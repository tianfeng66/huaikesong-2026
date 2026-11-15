"""A tiny skill-router agent for the B70 local voice chain.

The agent is deliberately small: deterministic skills handle functional
requests, and a chat backend handles open-ended / kawaii conversation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Protocol
import time


@dataclass
class Context:
    session_id: str
    user_text: str
    history: list[dict[str, str]] = field(default_factory=list)
    facts: dict[str, str] = field(default_factory=dict)
    now: float = field(default_factory=time.time)
    memory: Any = None
    robot_api: Any = None
    request_id: str = ""
    stop_require_wake: bool = False
    wake_words: tuple[str, ...] = ("小B",)


@dataclass
class SkillResult:
    text: str
    source: str = "skill"          # skill | policy | repeat | fallback
    data: dict[str, Any] = field(default_factory=dict)
    cacheable: bool = True
    latency_ms: float = 0.0


class Skill(Protocol):
    name: str

    def match(self, text: str, ctx: Context) -> float: ...

    def run(self, text: str, ctx: Context) -> SkillResult: ...


@dataclass
class AgentEvent:
    kind: str                      # route | text | delta | done | error
    text: str = ""
    source: str = ""
    skill: str = ""
    score: float = 0.0
    data: dict[str, Any] = field(default_factory=dict)


class Agent:
    """Route one utterance to a skill or the chat backend."""

    def __init__(
        self,
        skills: list[Skill],
        chat: Any,
        memory: Any,
        *,
        threshold: float = 0.55,
        robot_api: Any = None,
    ) -> None:
        self.skills = list(skills)
        self.chat = chat
        self.memory = memory
        self.threshold = threshold
        self.robot_api = robot_api

    def route(self, text: str, ctx: Context) -> tuple[Skill | None, float]:
        best_skill: Skill | None = None
        best_score = 0.0
        for skill in self.skills:
            try:
                score = float(skill.match(text, ctx))
            except Exception:
                score = 0.0
            if score > best_score:
                best_skill, best_score = skill, score
        return (best_skill, best_score) if best_score >= self.threshold else (None, 0.0)

    def respond(self, text: str, ctx: Context) -> Iterator[AgentEvent]:
        ctx.memory = self.memory
        if ctx.robot_api is None:
            ctx.robot_api = self.robot_api
        ctx.facts = dict(self.memory.data.get("facts", {}))
        skill, score = self.route(text, ctx)

        if skill is not None:
            started = time.monotonic()
            try:
                result = skill.run(text, ctx)
            except Exception as exc:
                result = SkillResult(
                    "诶嘿，我刚刚卡住了，再说一遍好不好～",
                    source="fallback",
                    data={"error": f"{type(exc).__name__}: {exc}"},
                )
            result.latency_ms = (time.monotonic() - started) * 1000
            yield AgentEvent(
                "route", source=result.source, skill=skill.name,
                score=score, data={"latency_ms": round(result.latency_ms, 2), **result.data},
            )
            yield AgentEvent(
                "text", text=result.text, source=result.source,
                skill=skill.name, data={"cacheable": result.cacheable, **result.data},
            )
            self.memory.record(text, result.text)
            return

        yield AgentEvent("route", source="llm", skill="chat", score=0.0)
        pieces: list[str] = []
        try:
            for fragment in self.chat.stream(text, ctx):
                pieces.append(fragment)
                yield AgentEvent("delta", text=fragment, source="llm", skill="chat")
        except Exception as exc:
            yield AgentEvent("error", text=f"{type(exc).__name__}: {exc}", source="llm", skill="chat")

        full = "".join(pieces).strip()
        if full:
            self.memory.record(text, full)
        yield AgentEvent("done", text=full, source="llm", skill="chat")
