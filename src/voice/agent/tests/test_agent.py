from __future__ import annotations

from agent.core import Agent, Context
from agent.memory import MemoryStore
from agent.skills import (
    DateSkill,
    DeliverPolicySkill,
    GreetSkill,
    MotionPolicySkill,
    NameGetSkill,
    NameSetSkill,
    TimeSkill,
    default_skills,
)
from agent.validator import validate


class FakeChat:
    def stream(self, user_text: str, ctx):
        yield "好呀，我在听呢～"


def make_context(memory=None, text: str = "") -> Context:
    return Context(session_id="test", user_text=text, memory=memory)


def test_deliver_policy_is_safe():
    text = "请把沙包递给我"
    result = DeliverPolicySkill().run(text, make_context(text=text))
    assert "递不了" in result.text
    assert validate(text, result.text) == ""
    assert "你" not in result.text.replace("帮你", "")


def test_motion_policy_never_claims_action():
    result = MotionPolicySkill().run("停下来", make_context(text="停下来"))
    assert "不能执行" in result.text
    assert validate("停下来", result.text) == ""


def test_name_memory_roundtrip(tmp_path):
    memory = MemoryStore(tmp_path / "memory.json")
    ctx = make_context(memory, "我叫小月")
    NameSetSkill().run("我叫小月", ctx)
    assert memory.fact("name") == "小月"

    ctx2 = make_context(memory, "我叫什么")
    assert "小月" in NameGetSkill().run("我叫什么", ctx2).text


def test_time_and_date_skills():
    time_text = TimeSkill().run("现在几点", make_context(text="现在几点")).text
    date_text = DateSkill().run("今天几号", make_context(text="今天几号")).text
    assert time_text.startswith("现在是")
    assert date_text.startswith("今天是")


def test_router_prefers_skill_and_falls_back_to_chat(tmp_path):
    memory = MemoryStore(tmp_path / "memory.json")
    agent = Agent(default_skills(), FakeChat(), memory)

    deliver = list(agent.respond("请把沙包递给我", make_context(memory, "请把沙包递给我")))
    assert deliver[0].kind == "route"
    assert deliver[0].skill == "deliver_policy"
    assert any(event.kind == "text" for event in deliver)

    greet = list(agent.respond("你好呀", make_context(memory, "你好呀")))
    assert greet[0].skill == "greet"

    joke = list(agent.respond("讲个笑话", make_context(memory, "讲个笑话")))
    assert joke[0].skill == "joke"

    chat = list(agent.respond("你觉得星星为什么会发光", make_context(memory, "你觉得星星为什么会发光")))
    assert chat[0].skill == "chat"
    assert any(event.kind == "done" for event in chat)


def test_validator_known_failures():
    assert validate("请把沙包递给我", "当然，你可以把沙包递给我。") == "direction"
    assert validate("请把沙包递给我", "沙包已经递到了您手中。") == "action_claim"
    assert validate("你好", "好的，我需要处理用户的请求。") == "reasoning"
    assert validate("请把沙包递给我", "请把沙包递给我。") == "parrot"
    assert validate("你好", "您好！我是小B，很高兴为您提供服务。") == "meta"
    assert validate("你好", "欸，我在呢～") == ""


def test_memory_persistence(tmp_path):
    path = tmp_path / "memory.json"
    first = MemoryStore(path)
    first.remember("name", "小月")
    first.record("你好", "我在呢～")

    second = MemoryStore(path)
    assert second.fact("name") == "小月"
    assert second.recent(1)[0]["user"] == "你好"
