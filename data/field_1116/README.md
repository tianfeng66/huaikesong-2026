# 现场标定与运行记录（2026-11-16 上午从算力机 B70 备份）

- `nav/waypoints.json`：当前使用的 6 个点位；`waypoints.bak_*.json` 是之前几次标定的备份
- `nav_marks.json`：标定时按键记录的里程计读数
- `workspace_config.json`：桌前"工作区"判定参数
- `ui/calib.json`、`ui/memory.json`、`ui/mission.json`：面板的标定状态、任务记忆、最后一次任务状态
- `ui/mission_speech.jsonl`：任务播报与语音问答记录
- `runs/run_*.log`：每次模型抓取的运行日志；`runs/guard.log`：安全守护日志

机器人本机上的遥操作录制（rosbag，共 47 GB）不在这里：其中 49 段已在 B70 的 `/root/adam-data/bags`（36 GB）。
