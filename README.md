# Adam2.0 · 具身智能危境取物系统

面向怀客松 2026 具身智能赛道的 TA2 双臂机器人项目。系统把语音交互、任务编排、底盘导航、视觉定位、VLA 抓取、现场控制面板和 Intel B70 端侧推理优化整合为一条可运行链路。

## 系统架构

```text
网页控制台 / 本地语音 Agent
          ↓
ui_server.py：鉴权、单任务互斥、命令入口
          ↓
mission.py：20 步任务编排、操作票、断点续跑
          ↓
adam.sh：模型、底盘、手臂和容器统一入口
          ↓
ROS 2 / Zenoh + π0.5 模型服务
          ↓
TA2 底盘、双臂和夹爪
```

机器人状态通过 JSON 和运行日志回流到控制台、语音播报与任务恢复模块。

## 主要模块

- `src/orchestrator/`：危境取物任务编排、操作票确认、失败恢复和重抓。
- `src/deploy/`：B70 端统一启动器、服务守护与部署入口。
- `src/nav/`：轮式里程计、点位规划和底盘闭环导航。
- `src/workspace/`：沙包定位、工作区视觉微调、手臂安全姿态和力矩守卫。
- `src/ui/`：现场控制台、Adam 助手页面、知识库与演示幻灯片。
- `src/voice/`：本地 ASR、TTS、对话模型、确定性技能路由与机器人接口。
- `src/deploy/pi05_edge/`：π0.5 在 Intel B70 上的推理优化适配。
- `teleavatar-sim/`：MuJoCo 仿真、数据导出、训练原型和测试。
- `data/`：现场标定、推理测量和运行日志快照。
- `docs/`：硬件资料、数据 SOP、模型版本、部署手册和评审材料。

## 任务链路

当前主流程包含 20 个步骤：起点检查、手臂准备、底盘进入工作区、视觉微调、VLA 抓取、持物确认、黄区停留、返回绿区、放置和回到起点。

预览任务：

```bash
python src/orchestrator/mission.py
```

真机执行会驱动机器人。请先阅读 `docs/DEPLOY_RULES.md` 与 `docs/deploy_runbook_codex.md`，并确保物理急停有人值守。

## B70 统一入口

部署到约定目录后，通过 `adam` 命令操作：

```bash
adam status
adam check
adam watch 20
adam pose right
adam run 30 right
adam nav plan P3
adam nav go P3
adam halt
```

具体参数以 `src/deploy/adam.sh` 为准。

## 安全约束

- 同一时间只允许一个机器人控制源。
- 会引起运动的步骤必须由急停员现场监护。
- 底盘包含速度上限、编码器过期停车、分段路线和退出零速。
- 手臂包含跟踪误差与关节力矩守卫。
- 断线、状态异常或输出不符合预期时，应停止任务并人工确认。
- 模型完成一次推理流程不等同于真实抓取成功，真机结果需单独记录。

## 测试

仿真测试示例：

```bash
cd teleavatar-sim
uv run --with mujoco --with gymnasium --with pytest python -I -m pytest tests
```

语音、端侧优化等模块还包含各自的测试脚本，详见对应目录。

## 重要文档

- `docs/DEPLOY_RULES.md`：分支、目录归属与 B70 部署规则。
- `docs/deploy_runbook_codex.md`：真机部署和安全操作手册。
- `docs/model_versions.md`：P0.5、V1、V2、V3 模型版本记录。
- `docs/pi05_b70_edge_results_20261116.md`：B70 推理优化测量。
- `robot_ta2.md`：TA2 硬件、ROS 2 接口和坐标系。
- `ta2_cases.md`：TA2 相关案例与技术资料。

## 当前性质

这是竞赛现场形成的工程快照，包含部分硬编码路径、现场网络参数和实验数据。迁移到其他设备前，请先整理依赖、运行配置和安全策略。
