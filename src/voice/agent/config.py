"""Build the agent from a JSON config and environment overrides."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .chat import ChatClient
from .core import Agent
from .memory import MemoryStore
from .robot_api import RobotApiClient
from .skills import default_skills
from .tts import BreezeTts


def build_agent(
    config_path: Path,
    report,
    *,
    cfg_scale: float | None = None,
) -> tuple[Agent, MemoryStore, BreezeTts, dict]:
    config_path = Path(config_path)
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    base = config_path.parent

    memory_cfg = cfg.get("memory", {})
    memory = MemoryStore(
        base / memory_cfg.get("path", "state/memory.json"),
        max_turns=int(memory_cfg.get("max_turns", 40)),
        prompt_turns=int(memory_cfg.get("prompt_turns", 6)),
    )

    chat_cfg = cfg.get("chat", {})
    endpoint = os.environ.get(
        "B70_VOICE_LLM_URL",
        chat_cfg.get("endpoint", "http://127.0.0.1:18139/v1/chat/completions"),
    )
    chat = ChatClient(
        endpoint,
        chat_cfg.get("model", "deepseek-local"),
        memory,
        temperature=float(chat_cfg.get("temperature", 0.6)),
        top_p=float(chat_cfg.get("top_p", 0.9)),
        max_tokens=int(chat_cfg.get("max_tokens", 48)),
        repeat_penalty=float(chat_cfg.get("repeat_penalty", 1.1)),
        persona=chat_cfg.get("persona"),
    )

    tts_cfg = cfg.get("tts", {})
    use_cfg = (
        float(cfg_scale)
        if cfg_scale is not None
        else float(os.environ.get("B70_VOICE_CFG_SCALE", tts_cfg.get("cfg_scale", 2.0)))
    )
    tts = BreezeTts(
        host=tts_cfg.get("host", "127.0.0.1"),
        port=int(os.environ.get("B70_VOICE_TTS_PORT", tts_cfg.get("port", 18137))),
        voice_id=tts_cfg.get("voice_id", "atipiu_voice02_116s_v1"),
        instruction=tts_cfg.get(
            "instruction",
            "用自然温暖、关切的语气说话，语速适中，情绪轻柔真诚，不要夸张。",
        ),
        cfg_scale=use_cfg,
        cache_dir=base / tts_cfg.get("cache_dir", "state/audio_cache"),
        report=report,
        first_cfg_scale=float(tts_cfg["first_cfg_scale"])
        if tts_cfg.get("first_cfg_scale") is not None
        else None,
    )

    robot_cfg = cfg.get("robot_api", {})
    robot_api = RobotApiClient(
        url=os.environ.get("B70_UI_URL", robot_cfg.get("url", "http://127.0.0.1:18790")),
        key=robot_cfg.get("key", ""),
        key_file=robot_cfg.get("key_file", "/root/adam-data/ui/ui.key"),
        enabled=robot_cfg.get("enabled", "auto"),
        guarded=bool(robot_cfg.get("guarded", True)),
        dry_run=bool(robot_cfg.get("dry_run", False)),
        timeout=float(robot_cfg.get("timeout", 4.0)),
        who=robot_cfg.get("who", "voice"),
        report=report,
    )

    agent = Agent(
        default_skills(),
        chat,
        memory,
        threshold=float(cfg.get("router_threshold", 0.55)),
        robot_api=robot_api,
    )
    return agent, memory, tts, cfg
