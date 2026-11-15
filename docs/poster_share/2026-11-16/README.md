# 灵御 TA2.0 学术海报分享

**上肢–底盘动作解耦：以工作区为接口的移动操作框架**

2026-11-16 · 怀客松 2026 · 竖版易拉宝 79 cm × 202 cm

[下载完整分享包 ZIP](https://github.com/Dalaoyuan2020/huaikesong-2026/raw/refs/heads/main/docs/poster_share/2026-11-16/TA2_academic_poster_share_20261116.zip)

本包呈现「工程实现 → 软件交互 → 科学方法 → 应用拓展」的图形摘要结构。核心研究问题是：在有限抓取示范下，能否通过底盘落位和上肢起始姿态对齐，使移动任务中的抓取落在模型熟悉的工作区内？现有证据覆盖模块实现、单圈标定和隔离推理计时；系统性抓取对照与工业电力作业尚待验证。

## 三版预览

推荐 **C 白底期刊版** 作为后续学术排版的主方向：减少装饰，把方法、数据条件和应用边界放到清楚的位置。三版均已依据完整实拍补全升降立柱、轮式底盘和轮组。

| 版本 | 预览 | 79 × 202 cm 尺寸校样 | 风格 |
|---|---|---|---|
| **C · 白底期刊版（推荐）** | [PNG](images/poster_C_academic.png) | [PDF](output/pdf/poster_C_79x202cm_preview.pdf) | 白底、细线、青绿方法图，适合学术展示 |
| A · 浅蓝学术版 | [PNG](images/poster_A_lightblue.png) | [PDF](output/pdf/poster_A_79x202cm_preview.pdf) | 分区直观，适合现场快速阅读 |
| B · 深蓝工程版 | [PNG](images/poster_B_navy.png) | [PDF](output/pdf/poster_B_79x202cm_preview.pdf) | 深色高对比，突出系统工程 |

<img src="images/poster_C_academic.png" width="395" alt="白底期刊版：工程、软件、科学、应用四层，包含完整 TA2.0 底盘" />

<details>
<summary>A 浅蓝学术版</summary>

<img src="images/poster_A_lightblue.png" width="395" alt="浅蓝学术版" />

</details>

<details>
<summary>B 深蓝工程版</summary>

<img src="images/poster_B_navy.png" width="395" alt="深蓝工程版" />

</details>

## 内容与证据

- [学术内容稿](content/poster_content.md)：研究问题、四层内容、核心假设和验证计划。
- [证据与表述说明](content/evidence_notes.md)：每个数字的对象、测量条件、来源与适用范围。
- [可编辑技术路线](content/technical_route.md)：开发流程、运行设计、任务记忆与应用拓展的关系。
- [版式与印刷交接](layout_spec.md)：物理尺寸、二维码预留和下一轮排版要求。
- [生成提示词](generation_prompts.json)：供继续迭代的主要提示词与版本记录。
- [文件清单](manifest.json)：尺寸、文件大小和 SHA-256 校验值。

科学层围绕两个可检验命题展开：工作区对齐能否改善抓取；推理优化能否在既定配置下缩短策略延迟并保持可接受的动作差异。阶段状态和事件记录用于追踪技能执行；「长记忆」尚不能等同于已验证的跨任务检索或自主语言规划。

| 海报中的信息 | 必须一起阅读的条件 |
|---|---|
| v3 数据 207 段 | 95 段右手 + 112 段左手；数据量不代表训练或真机验收完成 |
| 4.5 cm | 单圈遥操作标定闭合误差，不是自主导航到位精度 |
| 213.19 → 191.50 ms，约 -10.2% | 同一 v1b、10 步去噪、视觉合批 + CPU 缩放、策略 P50、每路径 72 次隔离测试 |
| 语音交互原型 | 电脑麦克风与播放端；语音到任务 Agent 的联动尚待接入 |
| 工业电力场景 | 工作票 / 操作票约束的应用设想，尚未完成电力现场验证 |

数据出处固定在 [v0.3.1 时的代码提交 c2b02f1](https://github.com/Dalaoyuan2020/huaikesong-2026/commit/c2b02f19f003b71217bbfc5d0804920e7f229560)。本包沿用既有 [海报学术稿](https://github.com/Dalaoyuan2020/huaikesong-2026/blob/c2b02f19f003b71217bbfc5d0804920e7f229560/docs/poster_academic.md)，并按本轮四层结构整理新的分享版本。

## 原始设备照片

| 素材 | 用途 |
|---|---|
| [正面上半身实拍](assets/ta2_front_original.jpg) | 头部、胸部外壳、双臂和夹爪外观参考 |
| [全身与底盘实拍](assets/ta2_fullbody_original.jpg) | 升降立柱、车身和轮组参考；原图完整保留 |

两张照片由项目参与者在本轮对话中提供。`assets/` 保留原始照片；`images/` 为借助内置 ImageGen 生成的排版与机器人场景示意。示意图不作为现场实验照片或实机操作记录。使用前需维持这一标识；本包没有另行授予第三方素材的许可证。

## 交付状态

本次为**学术海报分享与方案预览包**。PDF 页面精确设置为 790 × 2020 mm，内嵌现有预览位图；它们用于尺寸校样，不能替代高分辨率印刷母版。最终印刷需重排可编辑文字、箭头与图表，并向制作商确认出血和底部卷入范围。

二维码按要求预留为空白，标注「项目网页与演示视频」。作者、单位、最终网页地址、演示视频和经核验的真机抓取结果待补。旧的三层结构和不符合实物外观的早期图未纳入当前分享包。

复现尺寸校样：安装 `Pillow`、`reportlab`、`pypdf` 后，在本目录运行 `python tools/build_package.py`。该脚本只生成 PDF 和清单，不连接机器人、不运行训练。
