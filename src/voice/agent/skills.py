"""Deterministic functional skills for the B70 voice agent."""

from __future__ import annotations

import operator
import re
from datetime import datetime, timedelta, timezone

from .core import Context, SkillResult

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover - fallback for minimal images
    TZ = timezone(timedelta(hours=8))

DELIVER_PATTERNS = (
    re.compile(r"(?:请|麻烦)?\s*(?:把|将)\s*(?P<obj>[^，。！？\s]{1,12}?)\s*(?:递|拿|送|给)"),
    re.compile(r"帮我\s*(?:递|拿|送|取)\s*(?P<obj>[^，。！？\s]{0,12}?)"),
    re.compile(r"(?:递|拿|送|给)\s*给我"),
    re.compile(r"(?:执行|启动|开始|跑一[圈轮])\s*(?:全流程|取物任务|取沙包|任务)"),
    re.compile(r"(?:完整)?(?:跑|走|执行|做)(?:一?[遍轮次])?(?:全)?流程|完整任务"),
    re.compile(r"(?:去)?(?:取|拿)(?:沙包|下包|杀包|砂包|傻包)"),
)
SANDBAG_ALIASES = ("沙包", "下包", "杀包", "砂包", "傻包", "茶包", "沙堡", "叉包")
MOTION_PATTERN = re.compile(
    r"停下来|别动|向前|向后|左转|右转|抓住|松开|放下|拿起|移动|走过去"
    r"|巡航|去起点|回起点|去绿区|去红区|去黄区|去航区|去皇区|去洗消区|去原点|去抬手位|去远位|P[0-5]"
    r"|从[黄航皇王]区回去|继续执行|继续任务|接着跑|从第\d+步继续"
    r"|设为起点|设定.*位置|重置.*位置|切换.*模型|V[123]模型"
    r"|起始姿态|抬手准备|手臂准备|手臂归位|启动客户端|上机检查|看沙包|检查夹爪|回放动作"
)
ROBOT_STOP_PATTERN = re.compile(
    r"快停下来|可停下来|停下来|快停下|停下|取消任务|中止任务|紧急停止|急停|停止运行|停止执行|别动|^(?:请)?(?:停止|取消|中止)(?:吧|呀)?$"
)
STRICT_STOP_PHRASE_PATTERN = re.compile(
    r"快停下来|可停下来|停下来|快停下|停下|停止|别动|急停|取消任务|中止任务"
)
XIAOB_STOP_ALIASES = (
    "小b", "小v", "小p", "小比", "小毕", "小笔",
    "小币", "小必", "小壁", "小逼", "小鼻", "小臂", "小贝", "小弟", "小米",
)
NEGATION_PREFIX = re.compile(r"不要|别去|别拿|别递|别抓|别放|别启动|别执行|不用|先别|不想要")
NEGATION_TARGET = re.compile(
    r"沙包|递|拿|送|取|抓|放|红区|黄区|绿区|起点|巡航|任务|启动|执行|移动|过去|P[0-5]"
)
AMBIGUOUS_PATTERN = re.compile(
    r"^(?:请|麻烦)?(?:把)?(?:那个|这个|它)(?:东西)?(?:递|拿|送)?给我[呀吧吗]?$"
    r"|^(?:请|麻烦)?(?:帮我)?(?:递|拿|送)给我[呀吧吗]?$"
)
ROBOT_STATUS_PATTERN = re.compile(
    r"现在到哪一步|到哪一步|任务进度|进度怎样|进行到哪|机器人状态|现在在哪|停在哪|位置在哪"
)
STOP_PATTERN = re.compile(r"别说了|安静|闭嘴|不要说了|停止说话|别讲了")
NAME_SET_PATTERN = re.compile(r"(?:我叫|我的名字是|叫我)\s*(?P<name>[\u4e00-\u9fa5A-Za-z0-9]{1,8})")
NAME_GET_PATTERN = re.compile(r"我叫什么|我的名字|你记得我|还记得我")
REPEAT_PATTERN = re.compile(r"(?:重复|跟我说|学我)(?:一遍|一下)?[:：]?\s*(?P<rest>.+)?")
MATH_PATTERN = re.compile(r"(?<![\d.-])(\d{1,4})\s*([+\-*/])\s*(\d{1,4})(?![\d.-])")
OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


def _first_object(text: str) -> str:
    for pattern in DELIVER_PATTERNS[:3]:
        match = pattern.search(text)
        if match:
            return (match.groupdict().get("obj") or "").strip()
    return ""


def _robot_enabled(ctx: Context) -> bool:
    return bool(ctx.robot_api is not None and getattr(ctx.robot_api, "enabled", False))


def is_robot_stop_command(text: str) -> bool:
    cleaned = re.sub(r"[\s，。！？,.!?]+", "", text)
    if not cleaned or STOP_PATTERN.search(cleaned):
        return False
    return bool(ROBOT_STOP_PATTERN.search(cleaned))


def is_strict_robot_stop_command(text: str, wake_words: tuple[str, ...] | list[str] = ("小B",)) -> bool:
    """Require both wake word (or 小B homophone) and a stop phrase."""
    compact = re.sub(r"[\s，。！？,.!?]+", "", text).lower()
    if not compact or STOP_PATTERN.search(compact):
        return False
    if not STRICT_STOP_PHRASE_PATTERN.search(compact):
        return False
    candidates: list[str] = []
    for word in wake_words or ("小B",):
        cw = re.sub(r"\s+", "", word).lower()
        if not cw:
            continue
        candidates.append(cw)
        if "小b" in cw:
            for alias in XIAOB_STOP_ALIASES:
                candidates.append(cw.replace("小b", alias))
    return any(c in compact for c in candidates)


def _detect_hand(text: str) -> str:
    if "左手" in text:
        return "left"
    if "右手" in text:
        return "right"
    if "自动" in text:
        return "auto"
    return "right"


def _parse_motion_command(text: str) -> tuple[str, str, str] | None:
    """Map spoken motion/navigation requests to (ui_cmd, arg, accept_speech)."""
    m_step = re.search(r"从第(\d+)步继续", text)
    if m_step:
        step = min(max(int(m_step.group(1)), 1), 18)
        return ("resume", f"{step}:{_detect_hand(text)}", f"收到，从第{step}步继续执行。")
    if re.search(r"从[黄航皇王]区回去|继续执行|继续任务|接着跑", text):
        return ("resume", f"13:{_detect_hand(text)}", "收到，开始从黄区返回绿区并回起点。")
    if re.search(r"设为起点|设定.*起点|重置.*起点", text):
        return ("navreset", "P0", "收到，已把当前位置设为P0起点。")
    if re.search(r"设为[黄航皇]区|设为原点|重置.*[黄航皇]区", text):
        return ("navreset", "P5", "收到，已把当前位置设为黄区原点。")
    m_model = re.search(r"切换.*V([123])|V([123])模型", text, re.IGNORECASE)
    if m_model:
        ver = "v" + (m_model.group(1) or m_model.group(2))
        return ("model", ver, f"收到，正在切换{ver.upper()}模型。")
    if "回放动作" in text:
        return ("replay", "", "收到，开始半速回放动作。")
    if re.search(r"巡航|跑一[圈轮]|导航一[圈轮]", text):
        return ("cruise", "1", "收到，开始底盘巡航一圈。")
    if re.search(r"红区远位|P4", text, re.IGNORECASE):
        return ("navgo", "P4", "收到，正在前往红区远位。")
    if re.search(r"红区|P3", text, re.IGNORECASE):
        return ("navgo", "P3", "收到，正在前往红区工作位。")
    if re.search(r"绿区远位|起点|P0", text, re.IGNORECASE):
        return ("navgo", "P0", "收到，正在返回绿区起点。")
    if re.search(r"抬手位|极限位|P1", text, re.IGNORECASE):
        return ("navgo", "P1", "收到，正在前往抬手位。")
    if re.search(r"绿区|P2", text, re.IGNORECASE):
        return ("navgo", "P2", "收到，正在前往绿区工作位。")
    if re.search(r"[黄航皇]区|洗消区|原点|P5", text, re.IGNORECASE):
        return ("navgo", "P5", "收到，正在前往黄区原点。")
    if re.search(r"起始姿态|抬手准备|手臂准备|手臂归位", text):
        hand = "zero" if "归位" in text or "回零" in text else _detect_hand(text)
        return ("pose", hand, "收到，手臂开始移动到准备姿态。")
    if "启动客户端" in text:
        return ("start", "", "收到，正在启动机器人客户端。")
    if "上机检查" in text:
        return ("check", "", "收到，正在执行上机前检查。")
    if "看沙包" in text:
        return ("watch", "15", "收到，正在查看桌面沙包位置。")
    if "检查夹爪" in text:
        return ("holding", _detect_hand(text), "收到，正在检查夹爪持物状态。")
    return None


class StopRobotSkill:
    """Highest-priority robot stop / cancel command."""

    name = "stop_robot"

    def match(self, text: str, ctx: Context) -> float:
        if getattr(ctx, "stop_require_wake", False):
            words = getattr(ctx, "wake_words", ("小B",)) or ("小B",)
            return 0.99 if is_strict_robot_stop_command(text, words) else 0.0
        return 0.99 if is_robot_stop_command(text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        if not _robot_enabled(ctx):
            return SkillResult(
                "我还没有连接动作接口，不能执行这个动作。",
                source="policy",
                data={"intent": "stop"},
            )
        res = ctx.robot_api.stop_task()
        return SkillResult(
            res.speak_text,
            source="robot_api",
            cacheable=False,
            data={"intent": "stop", "ok": res.ok, "status_code": res.status_code},
        )


class NegationGuardSkill:
    """Reject negated action sentences so they never start robot motion."""

    name = "negation_guard"

    def match(self, text: str, ctx: Context) -> float:
        if STOP_PATTERN.search(text) or is_robot_stop_command(text):
            return 0.0
        if NEGATION_PREFIX.search(text) and NEGATION_TARGET.search(text):
            return 0.98
        return 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult(
            "好的，不执行这个任务。",
            source="policy",
            data={"intent": "negated"},
        )


class AmbiguousTaskSkill:
    """Ask for clarification when the requested target object is ambiguous."""

    name = "ambiguous_task"

    def match(self, text: str, ctx: Context) -> float:
        cleaned = re.sub(r"[\s，。！？,.!?]+", "", text)
        return 0.96 if AMBIGUOUS_PATTERN.search(cleaned) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult(
            "你是想让我取红色沙包吗？请说把沙包递给我。",
            source="policy",
            data={"intent": "clarify"},
        )


class RobotStatusSkill:
    """Report real mission step / chassis position from ui_server."""

    name = "robot_status"

    def match(self, text: str, ctx: Context) -> float:
        return 0.94 if ROBOT_STATUS_PATTERN.search(text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        if not _robot_enabled(ctx):
            return SkillResult(
                "我还没有连接控制面板，查不到机器人进度。",
                source="policy",
                data={"intent": "status"},
            )
        res = ctx.robot_api.query_status()
        return SkillResult(
            res.speak_text,
            source="robot_status",
            cacheable=False,
            data={"intent": "status", "ok": res.ok},
        )


class DeliverPolicySkill:
    """Trigger the full mission chain when connected; otherwise refuse safely."""

    name = "deliver_policy"

    def match(self, text: str, ctx: Context) -> float:
        return 0.95 if any(pattern.search(text) for pattern in DELIVER_PATTERNS) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        obj = _first_object(text)
        if not _robot_enabled(ctx):
            return SkillResult(
                "我听到了，可我现在还递不了呢，对不起呀。",
                source="policy",
                data={"intent": "deliver", "object": obj},
            )
        if obj and not any(alias in text for alias in SANDBAG_ALIASES) and "全流程" not in text and "流程" not in text and "任务" not in text:
            return SkillResult(
                "我现在只会取红色沙包，还不会拿别的呀。",
                source="policy",
                data={"intent": "unsupported_object", "object": obj},
            )
        hand = _detect_hand(text)
        res = ctx.robot_api.start_task(
            "fullrun",
            f"1:{hand}",
            request_id=ctx.request_id,
            speak_on_accept="收到，已启动取沙包全流程。",
        )
        return SkillResult(
            res.speak_text,
            source="robot_api",
            cacheable=False,
            data={
                "intent": "fullrun",
                "hand": hand,
                "ok": res.ok,
                "status_code": res.status_code,
                "request_id": res.request_id,
                "dry_run": res.dry_run,
            },
        )


class MotionPolicySkill:
    name = "motion_policy"

    def match(self, text: str, ctx: Context) -> float:
        return 0.9 if MOTION_PATTERN.search(text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        if not _robot_enabled(ctx):
            return SkillResult(
                "我还没有连接动作接口，不能执行这个动作。",
                source="policy",
                data={"intent": "motion"},
            )
        mapped = _parse_motion_command(text)
        if mapped is None:
            return SkillResult(
                "我现在只能去标定好的点位或跑巡航哦。",
                source="policy",
                data={"intent": "unsupported_motion"},
            )
        cmd, arg, speak = mapped
        res = ctx.robot_api.start_task(
            cmd,
            arg,
            request_id=ctx.request_id,
            speak_on_accept=speak,
        )
        return SkillResult(
            res.speak_text,
            source="robot_api",
            cacheable=False,
            data={
                "intent": cmd,
                "arg": arg,
                "ok": res.ok,
                "status_code": res.status_code,
                "request_id": res.request_id,
                "dry_run": res.dry_run,
            },
        )


class StopSpeakingSkill:
    name = "stop_speaking"

    def match(self, text: str, ctx: Context) -> float:
        return 0.95 if STOP_PATTERN.search(text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("好呀，我不说啦。", source="skill")


class RepeatSkill:
    name = "repeat"

    def match(self, text: str, ctx: Context) -> float:
        return 0.8 if REPEAT_PATTERN.search(text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        match = REPEAT_PATTERN.search(text)
        rest = ((match.group("rest") if match else "") or "").strip(" ：:，。！？")
        if not rest or rest in {"一遍", "一下", "好吗", "好不好"}:
            return SkillResult("要重复哪一句呀？", source="skill")
        return SkillResult(f"你说的是：{rest}", source="repeat")


class NameSetSkill:
    name = "name_set"

    def match(self, text: str, ctx: Context) -> float:
        match = NAME_SET_PATTERN.search(text)
        return 0.9 if match and match.group("name") not in {"什么", "谁", "啥"} else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        match = NAME_SET_PATTERN.search(text)
        name = match.group("name") if match else ""
        if ctx.memory is not None and name:
            ctx.memory.remember("name", name)
        return SkillResult(f"记住啦，{name}～", source="skill", data={"fact": "name"})


class NameGetSkill:
    name = "name_get"

    def match(self, text: str, ctx: Context) -> float:
        return 0.96 if NAME_GET_PATTERN.search(text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        name = ctx.memory.fact("name") if ctx.memory is not None else ""
        if name:
            return SkillResult(f"你叫{name}呀～", source="skill")
        return SkillResult("你还没告诉我你的名字呢～", source="skill")


class TimeSkill:
    name = "time"

    def match(self, text: str, ctx: Context) -> float:
        return 0.85 if re.search(r"几点了?|现在几点|什么时间|报下时|报个时间|当前时间", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        now = datetime.now(TZ)
        return SkillResult(
            f"现在是{now.hour}点{now.minute:02d}分～",
            source="skill",
            cacheable=False,
        )


class DateSkill:
    name = "date"

    def match(self, text: str, ctx: Context) -> float:
        return 0.85 if re.search(r"几号|星期几|今天是什么日子|日期", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        now = datetime.now(TZ)
        return SkillResult(
            f"今天是{now.month}月{now.day}日，{WEEKDAYS[now.weekday()]}～",
            source="skill",
            cacheable=False,
        )


class MathSkill:
    name = "math"

    def match(self, text: str, ctx: Context) -> float:
        return 0.8 if MATH_PATTERN.search(text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        match = MATH_PATTERN.search(text)
        if not match:
            return SkillResult("这个我算不出来呀～", source="skill", cacheable=False)
        left, symbol, right = int(match.group(1)), match.group(2), int(match.group(3))
        try:
            result = OPS[symbol](left, right)
        except ZeroDivisionError:
            return SkillResult("不能除以零呀～", source="skill", cacheable=False)
        if isinstance(result, float) and result.is_integer():
            result = int(result)
        if isinstance(result, float):
            result = round(result, 2)
        return SkillResult(f"等于 {result} 呀～", source="skill", cacheable=False)


class JokeSkill:
    name = "joke"

    def match(self, text: str, ctx: Context) -> float:
        return 0.87 if re.search(r"笑话|讲个笑话|逗我|好笑", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult(
            "有一天，0 对 8 说：胖就胖吧，还系什么腰带呀～",
            source="skill",
        )


class SingSkill:
    name = "sing"

    def match(self, text: str, ctx: Context) -> float:
        return 0.87 if re.search(r"唱歌|唱一句|哼一段|唱首歌", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("好呀，我哼一句：啦啦啦，今天也要开心呀～", source="skill")


class StorySkill:
    name = "story"

    def match(self, text: str, ctx: Context) -> float:
        return 0.85 if re.search(r"讲故事|故事", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult(
            "从前有一只小B，每天在 B70 里等一个人来聊天～",
            source="skill",
        )


class FortuneSkill:
    name = "fortune"

    def match(self, text: str, ctx: Context) -> float:
        return 0.85 if re.search(r"运气|运势|会顺利|顺不顺", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("我觉得呀，今天会有小小的好事发生～", source="skill")


class WeatherSkill:
    name = "weather"

    def match(self, text: str, ctx: Context) -> float:
        return 0.85 if re.search(r"天气|下雨|冷不冷|热不热", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult(
            "我还没有联网查天气呢，不过出门记得照顾好自己呀～",
            source="skill",
        )


class ComfortSkill:
    name = "comfort"

    def match(self, text: str, ctx: Context) -> float:
        return 0.88 if re.search(
            r"好累|有点累|很累|累了|难过|不开心|压力|烦躁|想哭|委屈|困了|撑不住",
            text,
        ) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("辛苦啦，先歇一会儿好不好？", source="skill")


class PraiseSkill:
    name = "praise"

    def match(self, text: str, ctx: Context) -> float:
        return 0.86 if re.search(r"你真棒|好可爱|真厉害|喜欢你|你最好", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("诶嘿，被你这么一说，我有点开心～", source="skill")


class IdentitySkill:
    name = "identity"

    def match(self, text: str, ctx: Context) -> float:
        return 0.9 if re.search(r"你是谁|你叫什么|你是机器人吗|你是真人吗", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("我是小B呀，住在 B70 里的语音助手～", source="skill")


class HelpSkill:
    name = "help"

    def match(self, text: str, ctx: Context) -> float:
        return 0.85 if re.search(r"你能做什么|会什么|帮助|功能|会干什么", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult(
            "我可以陪你聊天，也能告诉你时间、日期，或者帮你记住名字～",
            source="skill",
        )


class ThanksSkill:
    name = "thanks"

    def match(self, text: str, ctx: Context) -> float:
        return 0.9 if re.search(r"谢谢|感谢", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("不客气呀，能帮上你就好～", source="skill")


class GreetSkill:
    name = "greet"

    def match(self, text: str, ctx: Context) -> float:
        return 0.85 if re.search(r"你好|嗨|在吗|早上好|晚上好", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("欸，我在呢，慢慢说就好～", source="skill")


class StatusSkill:
    name = "status"

    def match(self, text: str, ctx: Context) -> float:
        return 0.8 if re.search(r"你还好吗|状态|你在干嘛|你在做什么", text) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        return SkillResult("我在 B70 里陪着你呀～", source="skill")


class ZhenhuanEasterEggSkill:
    """High-speed deterministic Zhenhuan & hackathon banter lines (cacheable, 1-4ms TTS hit)."""

    name = "zhenhuan_banter"

    _RULES: tuple[tuple[re.Pattern[str], str], ...] = (
        (
            re.compile(r"华妃|[年世]兰|欢宜香|一丈红"),
            "华妃虽跋扈，终究也是深宫里的可怜人罢了。",
        ),
        (
            re.compile(r"皇后|宜修|乌拉那拉|臣妾做不到"),
            "皇后表面端庄贤淑，心思却最是深沉不过。",
        ),
        (
            re.compile(r"皇上|四大爷|胖橘|雍正"),
            "那人薄情寡义，终究是错付了真心。",
        ),
        (
            re.compile(r"果郡王|允礼|十七爷|合欢"),
            "允礼风姿卓然，只叹造化弄人，终成遗憾。",
        ),
        (
            re.compile(r"眉庄|沈眉庄|眉姐姐"),
            "眉姐姐宁折不弯，是我在这宫里最真心的人。",
        ),
        (
            re.compile(r"安陵容|安小鸟|鹂妃"),
            "冰嬉虽美，人心却比如意算盘还要凉薄。",
        ),
        (
            re.compile(r"温实初|温太医"),
            "温太医仁心仁术，有他在身边总是安心的。",
        ),
        (
            re.compile(r"翠果|打烂她的嘴"),
            "翠果，还不快去看看红区的沙包摆好了没有～",
        ),
        (
            re.compile(r"逆风如解意"),
            "逆风如解意，容易莫摧残。",
        ),
        (
            re.compile(r"惊鸿舞"),
            "翩若惊鸿，婉若游龙，机械臂虽舞不来，抓沙包却是极稳的。",
        ),
        (
            re.compile(r"这福气给你|福气给你要不要"),
            "这进红区取危险品的福气，还是留给本宫的机械臂吧～",
        ),
        (
            re.compile(r"怀客松|黑客松|比赛|评委|拿奖|第一名|冠军|必胜|加油"),
            "怀客松赛场如深宫，咱们稳扎稳打，定能拔得头筹！",
        ),
        (
            re.compile(r"自我介绍|介绍自己|亮个相"),
            "本宫乃住在B70里的甄嬛，既能吟诗品茗，亦能替你红区取沙包。",
        ),
        (
            re.compile(r"背首诗|念首诗|作首诗|古诗"),
            "莫道深宫步步惊，红区取物亦从容。",
        ),
    )

    def match(self, text: str, ctx: Context) -> float:
        return 0.92 if any(pat.search(text) for pat, _ in self._RULES) else 0.0

    def run(self, text: str, ctx: Context) -> SkillResult:
        for pat, reply in self._RULES:
            if pat.search(text):
                return SkillResult(reply, source="skill")
        return SkillResult("深宫岁月漫长，且随本宫慢慢道来。", source="skill")


def default_skills() -> list:
    return [
        StopRobotSkill(),
        NegationGuardSkill(),
        AmbiguousTaskSkill(),
        RobotStatusSkill(),
        DeliverPolicySkill(),
        MotionPolicySkill(),
        ZhenhuanEasterEggSkill(),
        StopSpeakingSkill(),
        RepeatSkill(),
        NameSetSkill(),
        NameGetSkill(),
        TimeSkill(),
        DateSkill(),
        MathSkill(),
        JokeSkill(),
        SingSkill(),
        StorySkill(),
        FortuneSkill(),
        WeatherSkill(),
        ComfortSkill(),
        PraiseSkill(),
        IdentitySkill(),
        HelpSkill(),
        ThanksSkill(),
        GreetSkill(),
        StatusSkill(),
    ]
