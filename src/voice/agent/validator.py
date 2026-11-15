"""Reject the small model's known failure modes before they reach TTS."""

from __future__ import annotations

import re
import unicodedata

REASONING = (
    "用户", "我需要", "首先", "其次", "这个回复", "作为", "让我",
    "分析", "请求", "考虑到", "因此", "最后", "处理", "任务",
)
DIRECTION = re.compile(r"你(可以|能|会|只要)?把.{0,12}(递|拿|送|给)给我")
ACTION = re.compile(
    r"(已经|已完成|递到了|拿到|处理好了|马上|立刻).{0,10}(递|拿|放|抓|送)"
    r"|(正在).{0,6}(递|拿|放|抓|送)"
)
SPEAKABLE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")
META = (
    "很高兴为您",
    "有什么可以帮您",
    "我可以帮您",
    "请问有什么",
    "为您提供服务",
    "作为AI",
    "作为一个AI",
)


def normalize(text: str) -> str:
    return "".join(
        char for char in text
        if not char.isspace() and not unicodedata.category(char).startswith("P")
    )


def ngrams(text: str, n: int = 3) -> set[str]:
    return {text[i:i + n] for i in range(max(0, len(text) - n + 1))}


def overlap(reply: str, user: str) -> float:
    reply_grams = ngrams(normalize(reply))
    user_grams = ngrams(normalize(user))
    if not reply_grams or not user_grams:
        return 0.0
    return len(reply_grams & user_grams) / len(reply_grams)


def validate(user: str, reply: str) -> str:
    """Return an error code, or '' when the reply is safe to speak."""
    text = reply.strip()
    if not text or not SPEAKABLE.search(text):
        return "empty"
    if DIRECTION.search(text):
        return "direction"
    if ACTION.search(text):
        return "action_claim"
    if sum(marker in text for marker in REASONING) >= 2 or text.startswith(
        ("用户", "我需要", "首先", "这个回复")
    ):
        return "reasoning"
    if any(marker in text for marker in META):
        return "meta"
    if overlap(text, user) > 0.7:
        return "parrot"
    if len(normalize(text)) > 36:
        return "too_long"
    return ""


def echoes_history(reply: str, history: list[dict], current_user: str) -> bool:
    """Reject a reply that latches onto an earlier user turn."""
    for turn in history[-2:]:
        previous = str(turn.get("user", ""))
        if (
            previous
            and previous != current_user
            and len(previous) >= 2
            and previous in reply
        ):
            return True
    return False
