# TA2_USB 盘点（主办 U 盘，2026-11-14）

> U 盘制作时间 2026-11-11 15:42，共 1235 个文件、约 39.3 GiB（见 `VERSION.txt`）。
> 本目录只放**说明文档和小脚本**的副本；镜像和权重太大，不进仓库，用的时候从 U 盘拷到 B70。
> U 盘当**只读**：先拷到 B70 本地再用。根目录 `MANIFEST.sha256` 可校验全部文件（`sha256sum -c MANIFEST.sha256`）。

## 一、U 盘里有什么

```
TA2_USB/
├── VERSION.txt / MANIFEST.sha256      版本说明 + 全盘校验表
├── convert/   数据转换（rosbag → LeRobot v2.1）
│   ├── docker/rosbag2lerobot_0.2.0-20261030.tar   5.6G 转换镜像（加载后 21G）
│   └── rosbag_to_dataset_TA2/                      转换代码（已带 lerobot 子模块）
├── training/  训练（云端 A100 平台已装好，一般用不到这里）
│   ├── base_model.tar                              23G 预训练权重 pi05_base / pi0_base + tokenizer
│   ├── openpi-env/dist/openpi-env_v0.1.0.tar.gz    4.1G 训练镜像
│   └── openpi/                                     训练代码
└── deploy/    B70 上部署（推理 + 控制机器人）
    ├── server/openpi-xpu-env_v0.1.0.tar.gz         5.7G 推理镜像（Intel GPU，加载后 22G）
    ├── server/openpi/                              推理代码（分支 feat/teleavatar-v2-server-b70）
    ├── client/openpi-xpu-client_v0.2.1.tar.gz      1.1G 客户端镜像（ROS 2 + zenoh 桥 + 硬件解码）
    ├── client/openpi/                              客户端代码（分支 feat/teleavatar-v2-client-b70）
    └── client/run_client.sh                        客户端启停脚本
```

⚠️ U 盘根目录还有一个 `team5.zip`（A100 登录包，含私钥）。**不要拷进仓库，不要外传。**

## 二、本目录文件对照

| 文件 | U 盘原位置 | 讲什么 |
|---|---|---|
| `VERSION.txt` | 根目录 | 版本、文件数、校验方法 |
| `convert_README_docker.md` | convert/rosbag_to_dataset_TA2/ | **转换怎么跑**（B70 + VA-API），手柄 X/Y 分段规则 |
| `convert_README.md` | 同上 | 转换脚本全部参数、清洗工具 |
| `training_env_README.md` | training/openpi-env/ | 自己搭训练环境（云端平台已装好，备查） |
| `training_openpi_README.md` | training/openpi/ | openpi 训练流程、训练配置 |
| `deploy_server_env_README.md` | deploy/server/openpi-xpu-env/ | **B70 推理服务**：加载镜像、转 checkpoint、启动服务 |
| `deploy_server_openpi_README.md` | deploy/server/openpi/ | TeleAvatar 版 openpi 总说明 |
| `deploy_client_README.md` | deploy/client/ | **B70 客户端**：连机器人、回零、跑策略、安全停机 |
| `deploy_client_zenoh_README.md` | deploy/client/zenoh-bridge/ | zenoh 桥（客户端镜像已内置） |
| `deploy_client_run_client.sh` | deploy/client/ | 客户端启停脚本 |

## 三、全流程一页纸（都在 B70 上做，除了训练）

1. **转换**：`convert/docker` 镜像 → `convert_rosbag_to_lerobot.py`，头 960x480、腕 1280x400，先 `--max_episodes 2` 试转。
2. **训练**：数据 zip 后上传 A100 网页，配置 `pi05_teleavatar_v2_chassis`（带底盘 19 维动作）。
3. **转 checkpoint**：A100 训出的是 JAX，B70 推理要 PyTorch。用推理镜像跑 `convert_jax_model_to_pytorch.py`（CPU，约 32 GB 内存）。
   - 转完要在 `assets/` 里建软链接：底盘配置链接名是 `checkout_224_plus_no_scan_224`，其他配置是 `path-to-dataset`。
4. **推理服务**：`serve_policy.py --policy.config <和训练一样的配置名> --policy.pytorch-device xpu`，监听 8000。显存峰值约 7.3 GiB。
5. **客户端**：`ZENOH_ENDPOINT=tcp/<机器人IP>:9000 client/run_client.sh start` → `zero.py` 回零 → `main.py --prompt "任务描述"`。
   - 机器人 IP 现在是 `192.168.31.27`。

## 四、最容易踩的坑

- **服务端和客户端参数必须配套**：
  - 训练用底盘配置 → 服务端 `--policy.config pi05_teleavatar_v2_chassis`，客户端 `main.py` **必须加** `--enable-chassis`。
  - 服务端开了 `--rtc.enabled`，客户端才能加 `--rtc`，否则报 `Policy server did not return an RTC chunk id`。
- **机器人必须切到 API 模式**：remoteApp → System Config → Run mode = API，左右臂 = joint → Save config → Apply。不切，机器人不执行指令。
- **视频推流目标填 B70 的 IP**（UDP 8890）。
- **客户端要 root 跑**：先 `sudo -i`，再 `export OPENPI_DIR=<绝对路径>/client/openpi`。直接 `sudo run_client.sh` 变量传不进去。
- **只能有一个控制源**：B70 宿主机的 `zenoh-bridge-ros2dds.service` 要先停掉（7447 无监听），别在宿主机另起 zenoh 桥。
- **安全停机**：Ctrl-C，或 `run_client.sh stop`。**严禁 `docker stop/kill`**，否则底盘还会冲约 1 秒。
- **SSH 断线不会停程序**，机器人会继续动：断网先拍急停。
- **开底盘前**检查 `ros2 topic info -v /api/chassis/velocity` 有 `zenoh_bridge_ros2dds` 订阅且 RELIABLE；首次专人守急停，底盘先低速试方向。
