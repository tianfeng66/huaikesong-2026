# 进入工作区（抬手前检查 + 视觉伺服）

目标：开机 → 太近就后退 → 抬手 → 慢速靠近 → 沙包对准 → 交给 VLA 抓取。全程只用头部相机，不用深度。

| 文件 | 作用 |
|---|---|
| `sandbag_locator.py` | 在头部相机画面里找红色沙包（453 条数据第 1 帧识别率 98.5%） |
| `table_check.py` | 看蓝色桌布占画面多少，判断离桌子远近 |
| `servo_law.py` | 偏差 → 底盘速度（纯计算，可离线测试） |
| `enter_workspace.py` | 现场运行的主程序，三种模式 |
| `workspace_config.json` | 目标位置、容差、速度上限、方向正负号、桌子阈值 |
| `eval_locator.py` / `offline_check.py` | 用录好的数据离线验证 |

## 现场步骤（必须有人守急停）

前提：机器人 API 模式，视频推流到 B70，B70 客户端容器已 `start`。程序放在 B70 的 `/root/adam-data/ws/`。

```bash
RUN="client/run_client.sh exec python /ws/enter_workspace.py"   # 容器需挂载 /root/adam-data/ws:/ws

# 1. 只看不动：确认能看到桌子和沙包，读数合理
$RUN --mode watch --seconds 20

# 2. 标定桌子远近（一次性）：机器人分别停在离桌 40 / 60 / 80 cm，各存一帧，记下 centre_frac
$RUN --mode watch --seconds 3 --save /outputs/table_60cm.npz
#    现场手动确认「多远抬手不碰桌子」，把对应的 centre_frac 填进 workspace_config.json：
#    "table": {"calibrated": true, "raise_ok_centre_frac": <该距离的读数>}
#    参考：站在工作距离（昨晚采数据的位置）时 centre_frac ≈ 0.26–0.31。

# 3. 确认底盘方向：不加 --act 时只打印将要发的速度，不会动
$RUN --mode approach
#    然后加 --act 试 2 秒，看机器人是否朝让偏差变小的方向动；反了就把 config 里 sign 的正负号改掉。

# 4. 正式流程
$RUN --mode backoff --act          # 太近则后退，输出 RESULT: OK to raise arms
client/run_client.sh exec python examples/teleavatar_v2/zero_from_episode.py --dataset <数据集> --episode 154 --ramp-s 10
$RUN --mode approach --act         # 输出 RESULT: IN WORKSPACE 后再启动 main.py（VLA）
```

## 安全设计

- 不加 `--act` 永远不发指令。
- 速度上限 3 cm/s；看不到沙包或画面超过 0.3 秒没更新，立即发零速度。
- 后退最多 15 秒，靠近最多 20 秒，超时停车并返回非零退出码。
- 桌子阈值未标定时，`backoff` 拒绝移动。
- 退出时连发 5 次零速度；机器人自身在 1 秒没收到指令后也会停。
- 相机只看前方：**后退前必须有人确认身后没有人和物。**

## 已知限制

- 依赖蓝色桌布和红色沙包的颜色。
- 底盘方向正负号、桌子阈值还没在真机上确认（第 2、3 步）。
- 尚未在机器人实时画面上运行过，只用录制数据离线验证。
