# 怀客松（怀柔科学城 AI for Science 黑客松）· TA2 学习资源

> 2026-11-13 整理。主办方两条群消息：① TA2 使用及二次开发教学导航 ② 灵御真机数据集上线 HF。
> 教学导航文档标题即【怀客松】灵御TA2 —— 本赛事机器人 = 灵御 TA2（此前误归 E14 地瓜，已移正）。
> 作战笔记（日程/接口/安全）见 `ta2_battle_notes_2026-11-13.md`，本文件只管资源导航。

## 一、教学导航（总枢纽，飞书，2026-10-30 更新，已读全文）

https://dexteleop.feishu.cn/docx/Tlkvd8rUgoloAexReCpct1oAnDh

8 个板块及子文档：

| 板块 | 内容 | 链接/位置 |
|---|---|---|
| PPT 总览 | 授课 PPT | dexteleop.feishu.cn/drive/folder/P4qTfwcmplxsT7dWdwfcHXoenZX |
| 一、开箱及使用教程 | TA-2 新版说明书视频（含开箱） | 文档内嵌 mp4 |
| 二、产品手册 | **官网公开**用户手册 + 中文 PDF（11.5MB，文档内嵌）+ 培训用手册 | www.dexteleop.com/docs/user-manual；培训手册 docx token `QbG8deZqYouTgjx0kkAcBbkPnDf` |
| 三、二次开发教程 | **官网公开** TeleAvatar 2.0 开发者文档（已读全文，见作战笔记） | www.dexteleop.com/docs/teleavatar-2 |
| 三、Manager 平台 | 机器人管理工具下载 | kupdate.dexteleop.com |
| U盘文件结构 | 李一可 wiki | token `AlZJwsb6FiU4X3kQWwKcwylPn7d`（已读，见作战笔记） |
| 四、转换 Docker | 数据转换 Docker 使用指南 wiki | token `JElowi2xwi3EoQkOzmAcblLEnbc`（未读） |
| 五、训练 Docker | 训练 Docker 及代码使用说明 wiki | token `Z4D0waCKdiu8Uskb4yFcfrdSneh`（未读） |
| 六、部署 Docker | B70 部署 Docker 镜像/代码说明 wiki | token `XEhkwlMGqiLZhHkLF0IcpehTnDd`（未读） |
| 七、训练结果展示 | 货架取物 DEMO 视频（11.6零售B70.mp4） | 文档内嵌 |

异常处理：**第一时间联系现场工作人员/选手群**，不要自己修。

## 二、灵御开源数据集（Hugging Face，公开，2026-11-05 上线）

https://huggingface.co/datasets/LingYu-Robotics/lingyu-realworld-robotics-dataset

主办方口径：首次面向所有用户开放；开源版 139.4 小时（短期到达 1000 小时），13,263 episode，约 9.16 TB；TA2 双臂 VR 遥操作采集，3 路立体 RGB，视觉与关节/力矩/指令全程同步，LeRobot 格式开箱可用。

### 数据集卡片要点

| 项 | 值 |
|---|---|
| 总时长 / episode | 139.4 h / 13,263 条（22 子集 = 15 桌面任务族） |
| 总大小 | ~9.16 TB（39,789 MP4 + 13,263 Parquet） |
| 机器人 | 灵御 TA2 双臂：2 × 7 自由度 + 平行夹爪 |
| 采集 | VR 头显遥操作，第一人称；45 Hz 全流同步 |
| 相机 | 3 路立体 RGB：头部 3840×1920、左/右腕 2560×800 |
| 本体/动作 | 各 62 维（关节位置/速度/力矩 + 双臂末端位姿） |
| 格式 | LeRobot v2.1（Parquet + MP4/HEVC） |
| 许可 | CC BY-NC-SA 4.0（非商业） |

### 与怀客松比赛的关联

- 这是 **TA2 桌面操作数据（无底盘版）**；比赛是移动操作（含底盘）。转换后的 LeRobot 格式一致，读懂 62 维布局 = 读懂 TA2 本体接口。
- 夹爪走 effort 通道、手臂速度控制、末端位姿在肩坐标系、四元数 (x,y,z,w) —— 与官方开发者文档完全一致。
- 若走模仿学习路线，可直接拿相关子集做预训练/对照；官方对选中项目免费提供至多 1000 小时（contact@dexteleop.com）。零售场景数据需申请制，不在本次开源内。

### 下载（全量 9TB 别碰，按子集拉）

```bash
pip install -U "huggingface_hub[cli]"
hf download LingYu-Robotics/lingyu-realworld-robotics-dataset --repo-type dataset \
  --local-dir ./lingyu --include "fold_towel_into_box/*" "place_apple_on_plate/*"
```

```python
from lerobot.common.datasets.lerobot_dataset import LeRobotDataset  # v2.1
ds = LeRobotDataset(repo_id="LingYu-Robotics/lingyu-realworld-robotics-dataset",
                    root="./lingyu/fold_towel_into_box")  # root 必须指到子集文件夹
frame = ds[0]  # observation.state / action 均 (62,)
```

注意：只传 repo_id 不传 root 加载不了（仓库根无 meta/）；HF 网页 viewer 渲染不了多子集结构。

### 62 维布局速查（所有子集一致）

| 维度 | 内容 |
|---|---|
| 0–6 / 8–14 | 左/右臂 7 关节位置（rad） |
| 7 / 15 | 左/右夹爪电机位置（rad；动作侧恒 0） |
| 16–30 | 双臂 14 关节速度指令（rad/s） |
| 32–46 | 关节力矩（仅观测；动作侧恒 0，速度控制） |
| 39 / 47 | 夹爪指令（Nm，动作通道），官方公式换算 [0,1] 扳机值 |
| 48–61 | 双臂末端位置（m）+ 朝向四元数 (x,y,z,w)，肩坐标系 |
