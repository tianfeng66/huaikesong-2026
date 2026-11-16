# 算力机（B70）部署规则 · 请先读这一页

> 2026-11-16 队长定。原因：今天 09:19 一次语音部署把底盘行驶程序和任务流程程序盖回了旧版，点动、倍速、操作票、手臂放下全部失效，直到有人用的时候才发现。

## 一句话

**各管各的目录，各推各的分支。不要往别人的目录里拷文件。**

## 谁管哪里

| 目录（B70 上） | 仓库里对应 | 归谁 | 别人能不能改 |
|---|---|---|---|
| `/root/adam-data/ui/`（面板、Adam 页、幻灯片、任务流程 `mission.py`） | `src/ui/`、`src/orchestrator/` | 队长 / 助手 | **不能**。要改先在群里说 |
| `/root/adam-data/deploy/`（`adam.sh`、`outputs/nav/`、`outputs/ws/`） | `src/deploy/`、`src/nav/`、`src/workspace/` | 队长 / 助手 | **不能** |
| `/root/adam-data/tools/` | `src/b70_tools/` | 队长 / 助手 | **不能** |
| `/root/breeze-b70-test/`（语音识别、语音合成、对话模型） | `src/voice/` | 语音的同学 | 队长这边只读，不改 |
| `/root/adam-data/pi05-267-*`、`edge-*`（推理优化） | `docs/pi05_*`、`data/pi05_b70_*` | 做推理优化的同学 | 队长这边只读，不改 |

## 语音怎么和面板对接（不需要改面板文件）

- 读播报：`/root/adam-data/ui/mission_speech.jsonl`（每行一条，任务每一步都会写）
- 下指令：`POST http://127.0.0.1:18790/api/voice`，`{"text":"取沙包","who":"语音"}`，带请求头 `X-Key`
- 回答操作票：`POST /api/confirm`，`{"yes":true,"choice":"table"}`（`choice` 可为 `handover` / `table`）
- 查项目资料：`GET /api/kb?q=闭合误差&k=3`
- 停：`POST /api/stop`
- 这些接口不够用，告诉队长加，不要直接改 `ui_server.py` / `mission.py`

## Git 怎么推

- **`main` 分支只由队长这边推**，它对应 B70 上正在跑的版本。
- 语音的改动推到 **`voice` 分支**；推理优化推到 **`edge` 分支**。要进 `main` 提 PR，或在群里说一声由队长合并。
- 部署前先 `git pull`。**不要把自己电脑上旧的 `src/ui/`、`src/nav/`、`src/orchestrator/` 拷到 B70。**

## B70 上的保护

- 上表里队长这边的 25 个程序文件加了只读锁（`chattr +i`）。往上面拷文件会报 `Operation not permitted`，这是有意的，**不要解锁**。
- 确实要改：在群里说，由队长这边执行 `tools/deploy_lock.sh unlock` → 更新 → `python3 ui/make_manifest.py` → `tools/deploy_lock.sh lock`。
- 面板上的「自检」会核对这 25 个文件是不是当前版本。任何人部署完任何东西，都请点一次自检，看到 `SELFCHECK OK` 再离开。

## 出了问题

- 自检里「程序文件是最新版」报 BAD：先别跑任务，告诉队长，一分钟能装回。
- 被覆盖前的文件备份在同目录下，文件名带 `.codex_0919`、`.teammate_0241`。
