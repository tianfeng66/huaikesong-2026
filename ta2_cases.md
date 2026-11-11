# 灵御 TA2 背景调查 · 案例库

> 目的：赛题未公布，先把"这台机器能干什么、别人怎么干成的、我们照哪条路走"摸清楚。
> 口径：GitHub 全站 + 厂商公开资料 + 媒体稿，截至 2026-11-12 03:20。
> 分档：**① 功能应用（最高级）→ ② 模型训练 → ③ 数据采集 → ④ 模型本体 → ⑤ 官方基础**。越靠前越接近"现场能演示的东西"。

---

## 0. 一页结论

1. **GitHub 上没有"黑客松 TA2 参赛仓库"**。公开代码只有三类：厂商官方（dexteleop 组织）、2–3 个个人 fork、1 个高质量第三方仿真器。别指望抄现成方案，但有足够的零件。
2. **官方把链路打通了**：π0 / π0.5 base 权重 → 微调配置 → LeRobot 数据集 → 真机部署客户端，全在一个 fork 里，配置名就叫 `pi0_teleavatar_v2`。这条路是我们 48h 的主干道。
3. **最大的杠杆是那个第三方 MuJoCo 仿真器**（`Matisse06/AgenticTeleAvatar2.0`）：用厂商官方 URDF，渲染鱼眼相机，ROS 2 域 90 跑真机同款关节 API。**没摸到真机之前就能把代码写完**，这直接决定 11.14 上午能不能一次 bring-up 成功。
4. **功能层已经被官方赛事验证过**：申智杯三赛项（动态分拣 / 零件装配 / 物料搬运）全第一，且是遥操作模式按 0.5 折分后仍领先第二名 200+ 分。这三类动作就是最稳的选题池。
5. **风险不在算法在本体**：真机每晚 00:00–06:00 断电，实际 <30h；夹爪力控、关节数组顺序、单控制程序独占这几个坑，官方文档写得很细，但每个都能让不熟的人浪费半天。

---

## 第一档 · 功能与应用方案（这台机器能干什么）

### 1.1 官方赛事验证：申智杯（2026 WAIC，上海）

| 赛项 | 成绩（15 min 计件） | 单件节拍 | 能力要点 |
|---|---|---|---|
| 动态分拣 | **213 件** | < 4 s/件 | 动态传送带、姿态各异物料，双臂交替作业不间歇 |
| 零件装配 | **121 件** | 7 s/件 | 毫米级公差对位，左右手同步（一手持件一手装配） |
| 物料搬运 | **29 箱** | ~30 s/趟 | 跨层位取放，**全向底盘 + 升降立柱协同** |

- 全赛道 1451 支队伍报名，10 支进决赛；TA2 三赛项**全部第一**。
- 关键细节：TA2 以**远程控制**模式参赛，成绩按 **0.5 系数**折算后仍领先第二名 200+ 分。说明这套动作的节拍是"本体日常水平"，不是专门调出来的。
- 对我们的含义：**赛题大概率落在分拣 / 装配 / 搬运这三类工业动作的组合上**。选题别跑偏到"聊天陪伴"这类。

### 1.2 商业落地（说明哪些动作是真能连续跑的）

| 场景 | 内容 | 可信度 |
|---|---|---|
| 京东七鲜（太原门店） | 商超货架取货、转身、递出、补货，常态化运营，经过 5 轮以上 POC | 媒体稿 + WAIC 现场四天连续作业 |
| 百联等零售业态 | 跨品牌复制 | 媒体稿 |
| 单月百台量产交付 | 客户分四类：场景用户 / 科研机构 / 模型公司 / 数据采集场 | 媒体稿（2026 年在手订单 >1 亿元） |

> 商业落地给的不是技术细节，是**动作可行性背书**：货架取放、递送、补货这类"抓-移-放"长时序任务，是这台机器被反复验证过的。

### 1.3 遥操作 + 数据飞轮（官方主叙事）

官方把自己定位成"物理世界数据基础设施"，不是卖机器人。逻辑：遥操作作业 = 数据采集 = 模型训练原料。WAIC 展台四天连续作业，"每一次作业演示同时都在沉淀可训练的真机数据"。

**对我们的用法**：如果赛题是"完成某个作业"，最稳的路径是 —— 遥操作采集 30–60 条高质量 episode → 微调 π0.5 → 自主执行。而不是从零写规则。

### 1.4 第三方 Agentic 案例

| 仓库 | 内容 | 价值 |
|---|---|---|
| `Matisse06/AgenticTeleAvatar2.0` | MuJoCo 高保真仿真 + 智能体控制。含厂商最新 URDF（`teleavatar_urdf_20260928-v2`）、鱼眼相机渲染、ROS 2 仿真节点（域 90，拒绝真机域 29）、可驱动底盘（opt-in）、43 个单元/场景测试。还做了联合限位实测分析（左 joint1 仿真停在 -1.2 rad，真机允许 -1.8） | **离线开发环境的唯一开源实现**，见 §5.2 |
| `beitixiaomenghuwang/VLM-RL` | openpi 的末端位姿（end-effector）表示变体 policy | 如果关节空间学不动，可换末端空间 |

### 1.5 可复用任务模式池（来自官方开源数据集 15 类桌面任务）

折叠（毛巾/袜子）、盒子组装与折叠变形、形状配对、2–9 层积木堆叠、螺丝螺母分拣、盖子闭合、多物体分拣放置、桌面清理。

**这些都是有现成数据的任务类型**，赛题一旦命中其中一类，可以直接用公开数据预训练再微调。

---

## 第二档 · 模型训练

### 2.1 官方 openpi fork（`dexteleop/openpi`，分支 `lingyu_dataloader_v2.0`）

基于 Physical Intelligence 的 openpi，**V1/V2 两代代码完全分离**。分支列表：`main`、`dev`、`lingyu_dataloader_v2.0`、`mcap-dataloader`、`gxy`、`shihaoran`、`feat/desq-interp-gpu-decode`。

**三个开箱训练配置**：

| 配置名 | 模型 | 显存 | 说明 |
|---|---|---|---|
| `pi0_teleavatar_v2` | π0 全量微调 | > 70 GB（A100 80G / H100） | action_dim=32（对齐预训练权重），action_horizon=30，batch 64，20k steps |
| `pi05_teleavatar_v2` | π0.5 全量微调 | > 70 GB | `pi05=True`、`discrete_state_input=True` |
| `pi0_teleavatar_v2_low_mem_finetune` | π0 + **LoRA** | **> 22 GB（RTX 4090 可跑）** | `gemma_2b_lora` + `gemma_300m_lora` |

> **现实判断**：48h 里能用的只有 LoRA 这条路（4090 级别）。全量微调要 A100/H100，除非主办方云端算力给得到。

**数据配置类 `LeRobotTeleavatarV2DataConfig` 的三个关键开关**：

```python
prompt_from_task=True,          # 语言指令从 LeRobot 的 task 字段读
action_sequence_keys=("action",),  # 是 'action' 不是 'actions'
use_delta_joint_actions=False,  # V2 用绝对关节位置，不用增量
rotate_head_camera=False,       # V2 头部相机正装；V1 是倒装的，填 True
```

**五步微调流程**（官方 README）：
1. 下载 base 权重（`gs://openpi-assets/checkpoints/pi0_base` 或 `pi05_base`）
2. rosbag → LeRobot 数据集（用 `rosbag_to_dataset_TA2`）
3. 选/改训练配置
4. `scripts/compute_norm_stats.py` 算归一化统计量 ← **改了夹爪映射就必须重跑**
5. 启动训练

### 2.2 官方部署链路

```
zero.py（回 home，5 s 插值，100 Hz）→ serve_policy.py（server，端口 8000）→ main.py（client，WebSocket 拉动作）
```

- `--policy.config` **必须与训练配置一致**，否则图像裁切和夹爪换算错配，**静默失败**（不报错，只是动作很怪）。
- `--policy.dir` 目录下必须有 `assets/<dataset_name>/norm_stats.json`（训练时自动打包）。
- client 端 `ActionChunkBroker` 做动作分块，`--open-loop-horizon` 控制"执行几步再重新问策略"。

### 2.3 强化学习微调（进阶案例）

| 仓库 | 做法 | 判断 |
|---|---|---|
| `beitixiaomenghuwang/RL_teleavatar` | 基于 RLinf，用 **PPO 微调 π0.5**。奖励不用人工设计——直接取 π0.5 输出的 `progress` 字段（0–1）当 reward；`collect_teleavatar_rollouts.py` 真机采 rollout，迭代训练。含 lowmem 变体和 no-critic 变体 | 思路漂亮，但 48h 内跑 PPO 不现实。**当备选叙事，不当主路径** |
| `dexteleop/FastWAM` | 世界动作模型（World Action Model）官方代码 | 研究向，现场不用 |

---

## 第三档 · 数据采集

### 3.1 官方工具链 `rosbag_to_dataset_TA2`

一条命令把 rosbag2（`.db3` / `.mcap`）转成三种格式：

| 输出 | 用途 |
|---|---|
| **LeRobot v2.1** | π0/π0.5 微调（主路径） |
| 逐 episode **HDF5** | 传统模仿学习（ACT / Diffusion Policy） |
| **TFDS RLDS** | OpenVLA 系训练 |

**比转换更值钱的是它自带的数据清洗工具**（48h 里这些能救命）：

- 合并多个数据集（分人分时段采的合一份）
- 删除错误 episode
- 划分 train/test
- 统一 task 描述（语言指令不一致会显著影响 π0 系训练）
- rosbag 数据校验
- **自动检测并删除不合格 episode**（掉帧、时间戳异常）
- 带 URDF 的 3D 可视化器（同步看相机画面 + 机器人姿态）

环境硬要求：Ubuntu 22.04 + ROS 2 Humble + Python 3.11 + **CUDA 12.6+**（视频转码走 NVDEC/NVENC）+ LeRobot 0.3.3（深度修改版，必须用它的，不能装官方版）。

### 3.2 采集规格（决定数据能不能用）

| 项 | 值 |
|---|---|
| 频率 | 45 Hz，三路视频 + 状态 + 动作全部对齐到同一时间轴 |
| 视觉 | 头 3840×1920（2:1 立体）、双腕 2560×800（立体） |
| 状态维度 | 62 维（14 关节 pos/vel/effort + 2 夹爪 + 双臂末端位姿） |
| 动作维度 | 62 维（关节 pos/vel 目标 + 夹爪指令 + 末端目标位姿） |
| 存储 | 4 Mbps 码率下约 **10 GB/小时**；磁盘 90% 自动停录 |
| 落盘路径 | `/robotdata/data/recordbags`，每个任务一个子目录 |
| 下载 | Web 端"录制记录"或 SCP |

### 3.3 开源数据集（可直接用的存量）

139.4 小时 / 13,263 个 episode / 9.16 TB，15 类桌面任务，22 个桌面子集 + 1 个零售场景子集（后者需申请）。每条数据带"数据指纹"（可溯源到具体机器）+ 微秒级时钟同步 + 1 mm 末端绝对定位精度。

> **HF 上搜不到**（`teleavatar` / `dexteleop` / `lingyu` 均无结果），说明走的是自有渠道。现场若要，得问主办方或厂商。

### 3.4 无本体采集：DexUMI

官方还有一套"不带机器人"的采集设备：独立手部追踪 + 多模态传感，300 g+/台，用于现场抓取训练原料。**如果赛题允许"先采数据后训练"，这是省时间的旁路**。

### 3.5 采集规范建议（我们的执行版）

1. **每类任务 30–50 条**起步，宁可少而干净。
2. 每条 episode **同一初始位姿**（用 `zero_from_episode.py` 对齐到 episode 首帧）。
3. 语言指令**统一措辞**（例："把红色积木放到左侧盒子"），别混同义词。
4. 失败片段**当场删**，别指望后面筛（录制页有错误提示音，磁盘 90% 会停）。
5. 采完立刻跑一次 rosbag 校验，再转 LeRobot。

---

## 第四档 · 模型本体

### 4.1 可用的基础权重

| 模型 | 用途 | 检查点 |
|---|---|---|
| π0 | 微调 base（flow matching，3B 级 VLM + action expert） | `gs://openpi-assets/checkpoints/pi0_base` |
| π0.5 | 微调 base（开放世界泛化更好，knowledge insulation） | `gs://openpi-assets/checkpoints/pi05_base` |

预训练语料：10,000+ 小时机器人数据。**注意**：π0 是为 PI 自家机器人开发的，官方明说"不保证在你的平台上成功"——所以微调数据和超参比模型选择更关键。

### 4.2 输入输出契约（照抄就不会错）

**动作空间 16 维**：左臂 7 + 右臂 7 + 左夹爪 1 + 右夹爪 1。模型内部 `action_dim=32`（padding 到预训练维度，别改）。

**三路视觉输入映射**（这是官方验证过的，抄就行）：

| policy 输入 key | RTP 子画面 | 尺寸 | 含义 |
|---|---|---|---|
| `head_camera` | `head_left_eye` | 960×960 | 头部左目 |
| `left_color` | `left_wrist_right_eye` | 400×640 | 左腕**右**目（内侧） |
| `right_color` | `right_wrist_left_eye` | 400×640 | 右腕**左**目（内侧） |

> 腕部取"内侧眼"是训练时的口径，取反了模型照样跑、只是效果差。策略侧统一 resize 到 224×224。

**夹爪换算曲线**（trigger 0–1 → 电机前馈力矩 N·m，左右对称，零点在 0.10）：

```
trigger <  0.10:  effort = +2.0 × (1 − trigger/0.10)      # 张开段 +2.0 → 0
trigger >= 0.10:  effort = −1.6 × (trigger − 0.10)/0.90   # 闭合段 0 → −1.6
```

实操：全开 0.0，抓取 0.6–1.0（1.0 是额定最大闭合力），**避开 0.10–0.30**（零点附近几乎没力）。训练时 `TeleavatarInputs` 会做逆变换，**所以这个曲线改了必须重算 norm stats**。

### 4.3 推理资源与延迟

| 阶段 | 要求 |
|---|---|
| 推理 | NVIDIA GPU > 8 GB（RTX 4090 够），nvh265dec 硬解**必需**，无软解回退 |
| LoRA 微调 | > 22 GB |
| 全量微调 | > 70 GB（A100 80G / H100），不支持多机 |
| 控制侧 | 关节指令 ≥50 Hz，间隔 <0.15 s，否则零速保护 |

---

## 第五档 · 官方基础资料

### 5.1 文档与仓库索引

| 资源 | 地址 | 备注 |
|---|---|---|
| TA2 开发者文档 | `dexteleop.com/docs/teleavatar-2` | v0.1（2026-10-08），接口/坐标系/限位的唯一权威 |
| 官网 | `dexteleop.com` | 含产品页与咨询表单 |
| 开发者资源页 | `dexteleop.com/developer` | URDF / MuJoCo / Manager 工具下载 |
| `dexteleop/openpi` | 分支 `lingyu_dataloader_v2.0` | 训练+部署主仓库（fork 自 Physical-Intelligence/openpi） |
| `dexteleop/rosbag_to_dataset_TA2` | main / B70 | 数据转换+清洗（fork 自 TA1） |
| `dexteleop/rosbag_to_dataset_TA1` | — | TA1 版，可对比数据结构差异 |
| `dexteleop/FastWAM` | — | 世界动作模型 |
| `dexteleop/horus_client_demo` | master，C++ | Horus 图传客户端 SDK |
| `dexteleop/BMB_Demo` | 空仓（2026-11-11） | "面壁 HorusSDK 二开模式定制版"，刚建，值得盯 |
| `dexteleop/ta-lite`、`benti_dev`、`mcap` | — | 空仓 / MCAP 格式 fork |

### 5.2 URDF 与仿真资源（可直接下载）

| 文件 | 日期 | 大小 | 说明 |
|---|---|---|---|
| `teleavatar_urdf_20260928-v2.urdf` | 2026-10-08 | 40.5 KB | **最新**，修了 joint3 限位镜像问题 |
| `teleavatar_urdf_20260922.urdf` | 2026-09-22 | 40.4 KB | 修末端跟随、加基座别名 `left/right_base_virtual` |
| `urdf_20260825_textured9.21.7z` | 2026-09-21 | 118.6 MB | **完整资源包**（URDF + OBJ/MTL/PNG + STL 碰撞） |

下载直链前缀：`https://static.dexteleop.com/static/downloads/`

**第三方仿真器**：`Matisse06/AgenticTeleAvatar2.0`（2026-09-30 建，Python，33 MB 仓库）。它把官方 URDF + 网格转成 MuJoCo：17 个执行器（14 关节 + 升降 + 2 夹爪）、鱼眼相机渲染（head 每眼 960×960、腕 640×400，与真机一致）、ROS 2 仿真节点跑**真机同款关节 API**（域 90，拒绝 29）、可驱动底盘 opt-in。网格 590 MB 不在 git 里，要用它的 `unpack_assets.py` + 上面的 118.6 MB 资源包生成。

> **这是本次调查最有价值的一条**：赛前可以在仿真里把 `zero → serve_policy → main` 全链路跑通，甚至跑通"相机接图 → 策略推理 → 关节指令下发"。11.14 现场只需要换成真机 IP 和域 29。

### 5.3 需要申请/联系的东西

| 东西 | 怎么拿 |
|---|---|
| TeleAvatar Manager（设备管理工具） | 发企业名 + 工作邮箱到 `qiucongyi@dexteleop.com` 说明事由 |
| 零售场景数据集子集 | 受限申请 |
| 技术支持 | 商务 `business@dexteleop.com`；开发者社区（官网入口） |
| 数据指纹/标定文件 | 需向厂商索取（腕部相机标定是第三方仿真器的估算值） |

---

## 6. 现场怎么用（把上面的东西变成 48h 动作）

### 6.1 赛前（11.12–11.13，还在自己机器上）

- [ ] 拉 `dexteleop/openpi` 的 `lingyu_dataloader_v2.0` 分支，按 README 装 server（uv）+ client（conda + ROS 2 Humble）两套环境
- [ ] 装 MuJoCo 仿真器 + 下 118.6 MB 资源包，跑通 `play.py` 与 ROS 2 仿真节点
- [ ] 用仿真跑通 `zero → serve_policy → main`，确认 WebSocket、动作分块、16 维动作口径
- [ ] 备好 4090 级别机器做 LoRA（22 GB 门槛）
- [ ] 队伍分工按这条链切：环境/仿真 | 数据转换 | 训练 | 部署/真机

### 6.2 现场（11.14 上午培训 + 48h）

| 时段 | 动作 |
|---|---|
| 培训 2h | 只问三件事：① 赛题是否限定遥操作/自主 ② 给的 Docker 镜像版本与 openpi 分支是否对应 ③ 机器人 IP、是否 Pro 版（有无升降） |
| 11.14 下午 | bring-up 十条验收（见 `robot_ta2.md` §9），先用 `test.py` 验视频，再 `zero.py` 验关节 |
| 11.14 晚 | 采 10 条试采数据 → 立刻转 LeRobot → 跑一次 100 步 LoRA 冒烟，验证全链路通 |
| 11.15 | 正式采数（30–50 条/任务）+ 训练；并行做遥操作兜底方案 |
| 11.16 上午 | 换成训练好的策略，压测节拍；准备 30 min 真机评审的演示脚本 |

### 6.3 三条红线

1. **别在真机上从零调算法**。真机时间 <30h，仿真里能解决的都在仿真里解决。
2. **遥操作一定是兜底**。赛题若允许，先保交付再谈自主（申智杯的 0.5 系数说明规则通常给遥操作留了口子）。
3. **数据质量 > 数据量**。30 条干净 episode 胜过 100 条脏的；夹爪零点附近（0.10–0.30）的动作要特别避开。

---

## 7. 案例索引（全部链接）

**官方**
- https://github.com/dexteleop/openpi （分支 lingyu_dataloader_v2.0）
- https://github.com/dexteleop/rosbag_to_dataset_TA2
- https://github.com/dexteleop/rosbag_to_dataset_TA1
- https://github.com/dexteleop/FastWAM
- https://github.com/dexteleop/horus_client_demo
- https://github.com/dexteleop/BMB_Demo
- https://www.dexteleop.com/docs/teleavatar-2
- https://www.dexteleop.com/docs/teleavatar-2/resources/urdf
- https://www.dexteleop.com/developer

**第三方（真实的、可学的）**
- https://github.com/Matisse06/AgenticTeleAvatar2.0 — MuJoCo 仿真 + 智能体，最有价值
- https://github.com/beitixiaomenghuwang/RL_teleavatar — RLinf + PPO 微调 π0.5
- https://github.com/beitixiaomenghuwang/VLM-RL — 末端位姿表示变体
- https://github.com/JemiyWang/lingyu_openpi — 个人 fork，含 teleavatar_recorder

**名字撞车，别搞混（不是灵御 TA2）**
- `haomin1010/DexTeleop` — DexProj teleop workspace（另一套遥操作工作区）
- `hengliu-ai/dexteleop` — sEMG → AeroHand 灵巧手（完全不同的硬件）
- `JackBJ23/dexteleop-vla` — 空 README
- `henryhcliu/dexteleop-0` — 只是一篇论文的网页

**没找到的（不要白费时间搜）**
- GitHub 上没有怀客松 / 黑客松 TA2 参赛仓库
- HuggingFace 上没有 TA2 数据集或模型（`teleavatar`/`dexteleop`/`lingyu` 均空）
- 官方没有公开量化性能基准（只给了赛事节拍）
