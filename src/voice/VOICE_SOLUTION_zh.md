# B70 本地中文语音交互完整方案

更新：2026-11-15  
范围：电脑麦克风/扬声器 + B70 本地 ASR / LLM / TTS；不连接 TA2 运动接口。

## 1. 方案总览

```text
电脑麦克风（Realtek WASAPI，16 kHz 上行）
  → 32 ms PCM 帧，SSH 到 B70
  → server_voice_service.py（常驻多轮）
      → robot_audio_backend.dialogue.py
          ├─ Silero VAD：512 点 / 32 ms，250 ms 静音判停
          ├─ 原始音频 → sherpa-onnx 在线中文 Zipformer
          └─ 原始音频 → GTCRN → 同一个 ASR 的第二路识别
      → asr_final
      → agent（功能技能 + 闲聊）
          ├─ policy / skills：递东西、动作、停止、时间、日期、名字、算术、玩笑
          └─ chat：18139 稳定小B 或 18150 Chat-嬛嬛 1.8B
      → Breeze TTS 18137（音色 atipiu_voice02_116s_v1）
      → 24 kHz PCM 回电脑
  → 电脑扬声器（Realtek WASAPI，48 kHz）
```

电脑只做“采集 + 播放”；识别、对话、合成全部在 B70。

## 2. 三种运行模式

| 模式 | LLM | 用途 | 特点 |
|---|---|---|---|
| **稳定小B（默认）** | 18139 DeepSeek-R1-Distill-Qwen-1.5B | 日常助手 | 软萌治愈、短句；功能 policy 安全 |
| **甄嬛模式** | 18150 Chat-嬛嬛 1.8B | 角色扮演彩蛋 | 甄嬛味正；会叫用户“皇上”，功能仍走 policy |
| **0.5B 甄嬛 demo** | 18149 Qwen2.5-0.5B + LoRA | 快速演示 | 最快，但人设/知识不稳定，不建议正式使用 |

配置文件：

```text
agent/agent_config.json             稳定小B，18139
agent/agent_config_zhenhuan.json    甄嬛 1.8B，18150
```

## 3. 端口与模型

| 端口 | 服务 | 模型/说明 |
|---:|---|---|
| 18137 | Breeze TTS 2 v0.1.7 | `breeze-tts-2-q4_k.complete.gguf` |
| 18139 | llama.cpp 稳定对话 | `deepseek-1.5b-q4.gguf` + `deepseek-fast.jinja` |
| 18149 | 0.5B 甄嬛 demo | `qwen2.5-0.5b-instruct-q4_k_m.gguf` + `huanhuan_fast_lora.gguf` |
| 18150 | Chat-嬛嬛 1.8B | `chat-huanhuan-1.8b-Q4_K_M.gguf` |

模型速度（B70 Vulkan1，Q4_K_M，`pp64 / tg64`）：

| 模型 | pp64 | tg64 |
|---|---:|---:|
| Qwen2.5-0.5B | 1533 t/s | 193.5 t/s |
| Qwen2.5-1.5B | 886.8 t/s | 113.1 t/s |
| DeepSeek-R1-Distill-Qwen-1.5B | 888.4 t/s | 113.4 t/s |
| **Chat-嬛嬛 1.8B** | **1070.3 t/s** | **125.9 t/s** |

1.8B 比 1.5B 更快，是“质量/速度”最好的甄嬛选择。

## 4. 一轮语音的执行步骤

1. 电脑客户端打开 SSH channel，启动 `server_voice_service.sh`。
2. B70 启动一次 ASR 子进程；加载完成后发出 `ready`。
3. 服务构建 agent、预缓存常用 policy 音频；发出 `ready`（`continuous=true`）。
4. 客户端持续发送 32 ms、16 kHz、mono、s16le PCM；播放回复时发送静音，避免 TTS 被麦克风收回。
5. Silero VAD 检测到句尾（默认 250 ms 静音）；原始/降噪双路 ASR 给出 `asr_final`。
6. Agent 路由：
   - 功能意图 → policy/skill，直接给固定安全文本；
   - 开放式闲聊 → 18139 或 18150。
7. Breeze 合成 24 kHz PCM；服务器写 stdout；客户端重采样到 48 kHz 播放。
8. 服务器发 `turn_end`；客户端播放缓冲排空后重新打开 gate，进入下一轮。

## 5. 连续多轮机制

- **ASR 只加载一次**：`ROBOT_AUDIO_CONTINUOUS=1` 时，`robot_audio_backend.dialogue.py` 在 `matched` 后重置 stream/VAD/enhancer，继续监听，不退出。
- **服务常驻**：`agent/server_voice_service.py` 循环处理 `matched → respond → turn_end`。
- **半双工 gate**：客户端在播放期间发送零 PCM；避免 TTS 被麦克风重新识别。
- **记忆**：`MemoryStore` 保存 facts + 最近对话；`我叫小月` → `我叫什么` 能答“你叫小月呀～”。
- **缓存**：policy/静态技能的首个 PCM 可命中 `agent/state/audio_cache*/`，ASR final 后 1–4 ms 出声。

## 6. 实测结果

### 6.1 10 轮连续对话（不重启 ASR）

| 轮次 | ASR | 路由 | 回复 | ASR→首 PCM | ASR→完成 |
|---:|---|---|---|---:|---:|
| 1 | 请把沙包递给我 | deliver_policy | 我听到了，可我现在还递不了呢，对不起呀。 | 4.1 ms | 4.7 ms |
| 2 | 你好呀 | greet | 欸，我在呢，慢慢说就好～ | 1.8 ms | 2.4 ms |
| 3 | 我今天好累 | comfort | 辛苦啦，先歇一会儿好不好？ | 563.0 ms | 1783.1 ms |
| 4 | 现在几点 | time | 现在是23点21分～ | 514.4 ms | 1639.1 ms |
| 5 | 我叫小月 | name_set | 记住啦，小月～ | 537.3 ms | 1373.3 ms |
| 6 | 我叫什么 | name_get | 你叫小月呀～ | 470.0 ms | 1105.5 ms |
| 7 | 两个笑话（ASR 误识别） | joke | 有一天，0 对 8 说：胖就胖吧，还系什么腰带呀～ | 541.4 ms | 2986.7 ms |
| 8 | 你觉得华妃怎么样 | chat / 1.8B | 皇上英明睿智，华妃只是小小女子罢了。 | ~795 ms | 3113.1 ms |
| 9 | 停下来 | motion_policy | 我还没有连接动作接口，不能执行这个动作。 | 1.6 ms | 2.8 ms |
| 10 | 谢谢 | thanks | 不客气呀，能帮上你就好～ | 1.1 ms | 2.2 ms |

结论：

- 10 轮全部识别、全部路由正确，不重启 ASR，不串轮。
- 缓存 policy：ASR final 后 1–4 ms；端到端约 250–350 ms（含 250 ms VAD）。
- 未缓存技能：TTS 首音 470–560 ms；端到端约 0.7–0.9 s。
- 1.8B 闲聊：首音约 0.8 s；整段 2.6–3.1 s。
- ASR 对 TTS 测试音不是 100%：第 7 轮“讲个笑话”识别成“两个笑话”，但 JokeSkill 仍匹配；真人近讲需另测。

### 6.2 5 轮带音频保存

一次 5 轮测试保存了实际回复音频：

```text
C:\Users\llwxy\Downloads\新建文件夹\breeze_voice_test\pc_voice_results\session_20261115_232559.wav
C:\Users\llwxy\Downloads\新建文件夹\breeze_voice_test\pc_voice_results\session_20261115_232559.jsonl
```

内容：policy → greet → name_set → name_get → 1.8B chat；WAV 为 24 kHz mono s16le，可直接播放。

### 6.3 1.8B 甄嬛闲聊

| 用户 | 回复 |
|---|---|
| 你是谁？ | 我是甄嬛，家父是大理寺少卿甄远道。 |
| 皇上驾到！ | 皇上万福金安。 |
| 我今天好累。 | 我瞧你脸色不太好。 |
| 谢谢你。 | 举手之劳，不用谢。 |
| 你恨华妃吗？ | 若非华妃陷害我父亲及师妹，又何至于此呢？ |
| 用一句话说说你的性格。 | 我天性爽快决绝，爱憎分明。 |
| 你觉得华妃怎么样？ | 皇上英明睿智，华妃只是小小女子罢了。 |

1.8B 的甄嬛味和剧情知识明显好于 0.5B；但会把用户叫“皇上/王爷/姐姐”。这是剧本微调的强先验，适合“角色扮演彩蛋”，不适合当现代助手默认。

## 7. 延迟与 200 ms 判定

| 路径 | 首音（服务器侧，ASR final 后） | 端到端估计 |
|---|---:|---:|
| 缓存 policy / greet / thanks | 1–4 ms | 0.25–0.35 s |
| 未缓存技能 + CFG 2.0 TTS | 470–560 ms | 0.7–0.9 s |
| 1.8B 闲聊 + CFG 2.0 TTS | ~800 ms | ~1.0–1.1 s |
| 200 ms 实质模型回复 | 做不到 | 仅缓存 policy 接近 |

200 ms 只适用于“功能 policy + 缓存音频”；LLM 实质回复受 TTS 首音（300–500 ms）限制，当前 Breeze + 1.5B/1.8B 达不到。

## 8. 质量与安全

- **功能意图不交给 LLM 措辞**：
  - 递东西 → “我听到了，可我现在还递不了呢，对不起呀。”
  - 动作请求 → “我还没有连接动作接口，不能执行这个动作。”
- **validator** 拦截：方向反转、动作谎称、推理泄漏、复述、超长、meta。
- **不连接 TA2 运动接口**；LLM 文本永远不作为动作指令。
- **多人环境**：当前没有说话人验证；GTCRN 不是分离；建议 PTT / 近讲 / 定向麦克风；开放式麦克风需 AEC + 唤醒词。
- **半双工**：播放时客户端发静音，避免自触发；不支持 barge-in。

## 9. 文件与语音位置

### 9.1 B70 模型与音色

```text
/root/breeze-b70-test/
├── breeze-tts-2-q4_k.complete.gguf                  TTS 模型，约 2.4 GB
├── voices/
│   └── atipiu_voice02_116s_v1.breeze                音色档案，4.4 KB
│                                                    68 frames / 5.44 s
│                                                    ref_text：七点七个G的显存……
├── server.log                                       Breeze 服务日志
├── runtime/breeze-tts-2-v0.1.7-linux-x64-vulkan/    Breeze 可执行文件
├── local-dialogue/
│   ├── deepseek-1.5b-q4.gguf                        稳定对话模型，约 1.1 GB
│   ├── deepseek-fast.jinja                          快速模板
│   ├── llama-b12412/                                llama-server/bench/quantize
│   └── llama_server.log                             稳定 LLM 日志
├── bench_models/
│   ├── chat-huanhuan-1.8b-Q4_K_M.gguf               甄嬛 1.8B，1.17 GB
│   ├── huanhuan_1.8b.log                            1.8B 日志
│   ├── huanhuan_fast_lora.gguf                      0.5B 甄嬛 LoRA，348 KB
│   ├── qwen2.5-0.5b-instruct-q4_k_m.gguf            0.5B 基座，491 MB
│   ├── huanhuan_0.5b.log                            0.5B 日志
│   └── qwen2.5-1.5b-instruct-q4_k_m.gguf            1.5B 基准模型
├── asr-robot/
│   ├── robot_audio_backend.dialogue.py              连续/单轮 ASR 入口
│   ├── robot_audio_backend.dialogue.py.bak          原始备份
│   ├── vad_pipeline.py / speech_enhancer.py         VAD / GTCRN
│   ├── b70_stream.py / reply_cache.py               音频流 / 缓存
│   ├── asr_zh/                                      tokens/encoder/decoder/joiner
│   ├── models/silero_vad.onnx                        VAD 模型
│   ├── models/gtcrn_simple.onnx                      降噪模型
│   └── b70_asr_linux_pkgs/                          ASR Python 依赖
└── server-voice/release-20261115/
    ├── server_voice_service.sh                      常驻多轮启动入口
    ├── server_voice_turn.py/.sh                     旧单轮入口
    ├── server_voice_reply.py                        LLM 流 + TTS（旧）
    ├── server_voice_benchmark.py                   旧基准
    ├── agent/
    │   ├── server_voice_service.py                  常驻服务
    │   ├── run_agent_turn.py                        单轮 agent 入口
    │   ├── core.py / skills.py / validator.py       agent 框架
    │   ├── persona.py / chat.py / tts.py / config.py
    │   ├── agent_config.json                        稳定小B，18139
    │   ├── agent_config_zhenhuan.json               甄嬛 1.8B，18150
    │   ├── state/
    │   │   ├── memory.json                          稳定小B 记忆
    │   │   ├── memory_zhenhuan.json                 甄嬛记忆
    │   │   ├── audio_cache/                         稳定技能 PCM
    │   │   └── audio_cache_zhenhuan/                甄嬛技能 PCM
    │   └── tests/
    ├── agent_fixtures/                              10 条测试 WAV
    │   ├── 00.wav 请把沙包递给我
    │   ├── 01.wav 你好呀
    │   ├── 02.wav 我今天好累
    │   ├── 03.wav 现在几点
    │   ├── 04.wav 我叫小月
    │   ├── 05.wav 我叫什么
    │   ├── 06.wav 讲个笑话
    │   ├── 07.wav 你觉得华妃怎么样
    │   ├── 08.wav 停下来
    │   └── 09.wav 谢谢
    ├── results/                                     旧基准 WAV/JSON
    │   ├── synthetic_request.wav                    合成输入
    │   ├── server_reply_*.wav                       旧 1.5B 回复音频
    │   └── server_voice_benchmark_*.json
    └── dialogue_py312_linux/                        HTTP 依赖
```

### 9.2 B70 上“语音”到底存在哪

| 内容 | 位置 | 说明 |
|---|---|---|
| TTS 模型权重 | `breeze-tts-2-q4_k.complete.gguf` | 2.4 GB GGUF |
| 音色身份 | `voices/atipiu_voice02_116s_v1.breeze` | 4.4 KB 音色档案；68 frames / 5.44 s |
| 音色参考文本 | 上述 `.breeze` 内 `ref_text` | “七点七个G的显存，我就能跑起来……” |
| 音色参考音频 | Windows `reference_voice02.wav` | 264 KB；B70 上未单独保存 |
| 音色试听 | Windows `atipiu_voice02_b70_sample.wav` | 用户确认音色时的样音 |
| 旧固定应答 | Windows `b70_acknowledgement.wav` | “好的，我听到了。”，仅旧测试 |
| 技能缓存音频 | `agent/state/audio_cache*/ *.pcm` | 24 kHz mono s16le 裸 PCM，无 WAV 头 |
| 旧基准回复音频 | `results/server_reply_*.wav` | 24 kHz WAV，含 1.5B 回复 |
| 新保存回复音频 | Windows `pc_voice_results/session_*.wav` | 本次 5 轮实际回复 |
| 测试输入音频 | `agent_fixtures/00.wav`…`09.wav` | Breeze 合成的测试句 |
| 用户原始麦克风音频 | **不保存** | 连续服务只流式处理；PC 客户端不写麦克风录音 |
| 实时闲聊回复音频 | **默认不保存** | 流式回电脑扬声器；`--save-audio` 可保存为 WAV |

裸 PCM 转 WAV：

```bash
ffmpeg -f s16le -ar 24000 -ac 1 -i xxx.pcm xxx.wav
```

### 9.3 Windows 工程与模型

```text
C:\Users\llwxy\Downloads\新建文件夹\breeze_voice_test\
├── pc_voice_loop.py                         电脑麦克风/扬声器客户端
├── pc_voice_results\
│   ├── session_20261115_232559.wav          5 轮实际回复音频
│   └── session_20261115_232559.jsonl        对应事件日志
├── agent\                                   agent 源码（与 B70 同步）
├── server_voice_results\                    旧基准结果副本
├── reference_voice02.wav                    音色参考音频
├── atipiu_voice02_b70_sample.wav            音色试听
├── b70_acknowledgement.wav                  旧固定应答
└── breeze-tts-2-q4_k.complete.gguf          Breeze 模型副本

C:\Users\llwxy\Downloads\b70_bench_models\
├── chat-huanhuan-1.8b-Q4_K_M.gguf           1.17 GB，已拷到 B70
├── chat-huanhuan-1.8b-f16.gguf              3.78 GB，转换中间文件
├── huanhuan-1.8b-git\                       原始 safetensors
├── qwen2.5-0.5b-instruct-q4_k_m.gguf        491 MB
├── qwen2.5-1.5b-instruct-q4_k_m.gguf        1.1 GB
├── huanhuan_fast_lora.gguf                  348 KB
├── llama-win-cpu\                           llama-quantize.exe
└── pc_fixtures\00.wav…09.wav                10 条测试音
```

## 10. 运行命令

### 10.1 健康检查

```bash
curl -s http://127.0.0.1:18137/health
curl -s http://127.0.0.1:18139/health
curl -s http://127.0.0.1:18149/health
curl -s http://127.0.0.1:18150/health
curl -s http://127.0.0.1:18137/v1/voices
```

### 10.2 启动 1.8B（若未运行）

```bash
cd /root/breeze-b70-test/local-dialogue/llama-b12412
export LD_LIBRARY_PATH=/root/breeze-b70-test/vulkan/usr/lib/x86_64-linux-gnu
export VK_ICD_FILENAMES=/root/breeze-b70-test/vulkan/usr/share/vulkan/icd.d/intel_icd.json
export XDG_RUNTIME_DIR=/root/breeze-b70-test/xdg
nohup ./llama-server \
  -m /root/breeze-b70-test/bench_models/chat-huanhuan-1.8b-Q4_K_M.gguf \
  --host 127.0.0.1 --port 18150 --device Vulkan1 \
  --n-gpu-layers 99 --ctx-size 2048 --parallel 1 \
  --jinja --alias huanhuan-1.8b \
  > /root/breeze-b70-test/bench_models/huanhuan_1.8b.log 2>&1 < /dev/null &
```

### 10.3 电脑端连续语音

```powershell
$env:B70_PASSWORD='你的密码'

# 测试音回放 + 保存回复音频/事件
.\.venv\Scripts\python.exe -u pc_voice_loop.py `
  --wav ...\pc_fixtures\00.wav --wav ...\pc_fixtures\01.wav `
  --save-audio --log

# 真人麦克风（电脑麦克风 + 电脑扬声器）
.\.venv\Scripts\python.exe -u pc_voice_loop.py --mic --input-device 15 --seconds 30
```

### 10.4 停止

```bash
kill 951122   # 1.8B 测试实例
kill 903833   # 0.5B 测试实例
```

不要停止 18137 / 18139；服务进程在客户端断开后由 `server_voice_service.py` 终止 ASR 子进程。

## 11. 回滚

- ASR 连续模式：`/root/breeze-b70-test/asr-robot/robot_audio_backend.dialogue.py.bak` 恢复后即回到单轮行为。
- 旧单轮入口：`server_voice_turn.py` / `server_voice_turn.sh` 未改。
- 稳定模式：`agent_config.json`（18139）；甄嬛模式：`agent_config_zhenhuan.json`（18150）。
- 1.8B/0.5B 是独立端口，停止它们不影响 18137/18139。
- 模型/模板未改；无系统服务变更。

## 12. 已知限制与下一步

1. **真人麦克风未测完**：扬声器→麦克风回环被识别成“超市公司要么”，说明声学回环不可靠；需要真人近讲/耳麦/PTT。
2. **没有 AEC / barge-in**：播放时半双工发静音；用户不能边听边打断。
3. **多人环境**：无语者验证；GTCRN 不是分离；建议 PTT、近讲、定向麦克风；开放式麦克风需唤醒词 + AEC。
4. **1.8B 叫“皇上”**：剧本强先验；可当角色扮演彩蛋；现代助手默认用稳定小B。
5. **ASR 对合成测试音 9/10**：第 7 轮“讲个笑话”变“两个笑话”；真人语音需另测 CER/截断/误触发。
6. **200 ms**：只有缓存 policy 能接近；LLM 实质回复约 0.8–1.1 s 首音。
7. **版权**：Chat-嬛嬛 数据来自《甄嬛传》剧本；音色参考来自用户提供素材；仅内部 demo，不要公开分发模型/数据/音频。
8. **服务不自启动**：B70 重启后需重新启动 18137/18139/18150；建议后续做 systemd 或健康检查脚本。

## 13. 版本

- B70：Ubuntu 24.04，Python 3.12.3，109 逻辑 CPU，62 GiB
- GPU：2× Intel BMG G31；LLM 用 Vulkan1，TTS 用 Vulkan0
- llama.cpp：b12412
- Breeze TTS 2.cpp：v0.1.7
- sherpa-onnx：2.0.1；numpy 2.4.6；soxr 1.1.0
- 电脑：Python 3.11 venv，sounddevice / paramiko / soxr
- 音色：`atipiu_voice02_116s_v1`，CFG 2.0（质量优先）；CFG 1.0 更快但音色不同
