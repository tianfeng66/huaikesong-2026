# 11/14 开赛日冷启动清单 —— 从零到「AI 在 B70 上干活」

> 冷启动链条共四跳，仓库里每一跳的工具都已就位：
> **①能联网**（autorun.sh，U 盘离线装 Tailscale）→ **②能 SSH**（Tailscale SSH / sshd + 公钥）→ **③有 AI**（bootstrap_ai.sh / push_ai.sh）→ **④进矩阵**（tailnet 里 Mac/mini/309 全网可达）。
> 现场原则：authkey 只在命令行传，不进 U 盘、不进仓库；训练挂云端，B70 不赌隔夜。

## 〇、AI 层两条路（2026-11-13 上海 VPS 实测：大陆直连，全程不需要 VPN）

| 域名 | 大陆直连 | 用途 |
|---|---|---|
| `static-openapi.stepfun.com` | ✅ 200 | Step Code 安装器（国内 CDN） |
| `platform.stepfun.com` / `api.stepfun.com` | ✅ 通 | Step Plan 登录 / API |
| `controlplane` / `login` / `pkgs.tailscale.com` | ✅ 通 | **矩阵网络（tailnet）无需 VPN** |
| `api.z.ai` | ✅ 通 | Claude Code 的 GLM 中转 |
| `claude.ai` / `downloads.claude.ai` | ❌ 被墙 | CC 官方安装器不可达 → 用 `dist/` 离线二进制绕开 |

**路线 A（推荐 · 最简）—— Step Code**（StepFun 官方终端 AI 编码工具，`step` 命令，兼容大部分 CC 插件/MCP）：

```bash
# 安装（macOS / Linux / WSL；Windows PowerShell: irm .../install.ps1 | iex）
curl -fsSL https://static-openapi.stepfun.com/stepcode/install.sh | bash
step --version
# 授权（免浏览器登录，headless 直接跑）：
STEP_API_KEY=<key> step        # 或 TUI 里 /login 粘贴；脚本里可 --api-key
```

key 就在 `~/.config/claude-secrets/stepfun.env`（变量名 `STEP_API_KEY` 原生匹配）。机器有没有 VPN 都无所谓。

**路线 B（备份 · 已打包）—— Claude Code**：`dist/claude-linux-x64` 离线二进制 + GLM 中转配置，`push_ai.sh` 一键推到 B70/远端。给需要 CC 生态（多 Agent 流、现有 skill 库）的场合。

## 一、今晚只剩这几件事

| # | 事项 | 说明 |
|---|---|---|
| 1 | **Tailscale 后台生成 authkey**（只有你能做） | reusable + pre-authorized + 有效期到 11/17；key 存手机密码管理器，不进 U 盘不进仓库 |
| 2 | ~~U 盘烧录~~ → **已升级：冷启动包推上上海 VPS，B70/队友直接 curl 拉**（U 盘降为可选保险） | 下载基地：`http://111.229.200.105:443/hks-488c9ee8/`（注意必须带 :443，裸 80 是 2048 游戏）（443 端口明 HTTP + 随机路径令牌，内容全为公开产物、无密钥，INDEX.txt 含 SHA256） |
| 3 | 确认 dist/claude-linux-x64 在（~300MB，SHA256 已验） | 丢了重跑 `dist` 下载四行命令（见 push_ai.sh 注释） |
| 4 | 官网「参赛确认」自查已点 | 11/13 主持人说还有人没点，别当那一个 |
| 5 | （可选）家里任意 Linux 机器试跑一次 kit | 只验证"脚本不报错、二进制能跑"，5 分钟 |

**无 U 盘预案（已被 VPS 渠道取代为主线，2026-11-14）**：kit 全套已推上海 VPS（41G 空闲、systemd 服务 `hks-dl`、443 端口）。

```bash
# === 下载基地 http://111.229.200.105:443/hks-488c9ee8/ ===
# Step Code（AI 层主路线，国内 CDN + 本站双保险）：
curl -fO http://111.229.200.105:443/hks-488c9ee8/stepcode-install.sh && bash stepcode-install.sh && step --version
# Claude Code 离线二进制（AI 层备份路线）：
curl -fO http://111.229.200.105:443/hks-488c9ee8/claude-linux-x64 && chmod +x claude-linux-x64 && ./claude-linux-x64 install
# Tailscale 静态二进制（离线装）：
curl -fO http://111.229.200.105:443/hks-488c9ee8/bin/amd64/tailscale && curl -fO http://111.229.200.105:443/hks-488c9ee8/bin/amd64/tailscaled
# 接入脚本：
curl -fO http://111.229.200.105:443/hks-488c9ee8/autorun.sh && curl -fO http://111.229.200.105:443/hks-488c9ee8/bootstrap_ai.sh
```

- 安全口径：路径令牌 = 事实密码；内容全是公开 OSS 产物、零密钥；CC 二进制以 INDEX.txt 的 SHA256（`604d29a6…348e`）校验完整性。
- **赛后收尾（11/17 后）**：`ssh shanghai-vps-2222 'systemctl disable --now hks-dl && rm -rf /opt/hks-dl /etc/systemd/system/hks-dl.service'`
- 兜底链保持：VPS 渠道 → 手机热点 + Mac `scp` → U 盘（若烧了）→ 找主办。

## 二、现场第一小时剧本（B70 到手后）

| 步 | 动作 | 命令 / 出处 | 通过标准 |
|---|---|---|---|
| 0 | 主办给的账号密码记进手机密码管理器 | — | 不落在聊天记录/纸条上 |
| 1 | 组网：主办方网线 → 小米路由器，Mac 连同一 LAN | — | Mac 拿到 192.168.x.x |
| 2 | 找 B70 的 IP | 路由器后台 DHCP 列表（最快）；不行就 `./scan_lan.sh 192.168.x.0/24` | 拿到 IP |
| 2.5 | **小米路由器管理台**（miwifi.com 或 192.168.31.1）：把 B70 的 MAC **静态绑定到 192.168.31.70**，改掉默认管理密码并记录 | — | 三天里 LAN IP 永不变 |
| 3 | SSH 通 B70（首连输一次密码、确认一次指纹，属正常，30 秒） | `ssh <主办账号>@192.168.31.70` | 登进去 |
| 3.5 | **装公钥，此后免密** | `ssh-copy-id <主办账号>@192.168.31.70`（本机 id_ed25519，与 kit keys/ 同源） | 再 ssh 不问密码 |
| 4 | 测外网 | `ping -c2 223.5.5.5` | 通 → 走 5a；不通 → 走 5b |
| 5a | 在线装 Tailscale（约 30 秒） | `curl -fsSL https://tailscale.com/install.sh \| sh` | `tailscale version` 有输出 |
| 5b | 离线装（U 盘） | `cd /media/$USER/*/ta2kit && sudo bash autorun.sh --hostname hk-b70 --authkey <key>` | 终端打印 TS 地址 |
| 6 | 加入 tailnet（5a 路径补这步） | `sudo tailscale up --authkey <key> --hostname hk-b70 --ssh --accept-routes` | Mac 上 `tailscale status` 见 hk-b70 |
| 7 | Mac 走 tailnet 二次确认 | `ssh hk-b70`（先在 `~/.ssh/config` 加别名，见下） | 通 |
| 8 | **AI 上机（一键）** | 本仓 `./scripts/onboard/push_ai.sh <账号>@<IP>` | 末尾打印 claude 版本号 |
| 9 | 开工 | B70 上 `tmux new -s dev` → `claude` → 首问让他 `ls && echo ok` | CC 干活 |
| 10 | 收尾登记 | 看 U 盘 `RECEIPT.txt`；IP/账号/tailnet 名记进手机 | 队内可查 |

**Mac 侧别名**（拿到 IP 后 30 秒）：

```
Host hk-b70
  HostName 192.168.31.70        # 进 tailnet 后建议换成 100.x.y.z——跨天不变
  User  <主办账号>
```

mini / 309 上同样加一段，Agent 就能从任何一台机器连进去（第④跳）。

**每晚断电（00:00–06:00）重启后怎么自动回网**：tailscaled 是 systemd 服务，开机自启，tailnet 的 100.x 地址跨天不变 → `ssh hk-b70` 直接能连，LAN IP 变没变都不影响（绑定了静态租约更稳）。注意 **docker 容器不会自动重启**：隔夜任务一律放云端 tmux，B70 上收工前落盘 + git push。

## 三、队友电脑（谁到场给谁接上，组队硬截止 18:00）

| 队友设备 | 打法 |
|---|---|
| Mac / Windows 笔记本 | 不用 U 盘。同 LAN 直接 ssh B70；AI 两条路：本机装 Step Code（§〇 路线 A，一条命令+key）或 ssh 进 B70 用共享 AI（各开 tmux 会话） |
| Linux 本本要独立 AI | U 盘：`sudo bash autorun.sh --authkey <key>` 然后 `bash bootstrap_ai.sh --bin ai/claude-linux-x64 --settings-file cc_settings.json` |
| 什么都没有的手机 | Termius ssh 顶一晚，别在这上面耗时间 |

## 四、夜间与断电（00:00–06:00 场地断电）

- 长训练**一律云端**（抽签服务器）+ tmux/nohup + 日志；B70 每晚必掉线。
- 封板前把 checkpoint / 数据 / 代码三样**云端 + git push 双备份**，别赌 B70 磁盘。
- 回酒店后 tailnet 只能摸还活着的机器（云端）；B70 的活留到明早。

## 五、红线（与 TA2 作战笔记一致）

- 机器人控制类命令（心跳 / 关节 / 底盘 / 升降）：人在场 + 确认后才让 CC 执行；底盘首测 0.05 限速。
- 急停前扶臂；网线人拿着；机器人动时人不从前方近处经过。
- CC 的 sudo 按 README §5 最小授权（只放行 apt/systemctl），不开全局免密。

## 六、故障速查（详表见同目录 README.md §6）

| 症状 | 处置 |
|---|---|
| tailnet IP 全部超时（Mac） | 本机代理 TUN 抢了 100.64/10 路由 → `tailscale down && tailscale up` |
| 场馆封 UDP | Tailscale 自动回落 DERP(443)，能出网就能通，别慌 |
| `ssh xxx.local` 解析失败 | 用 IP，或 `scan_lan.sh` |
| claude 装完命令找不到 | `export PATH="$HOME/.local/bin:$PATH"` |
| claude.ai / downloads.claude.ai 不通 | 大陆网络正常现象 → U 盘离线二进制（`--bin`），这就是默认打法 |
| B70 磁盘报满 | 400G 总量，转换前清 `/robotdata` 旧 bag，分辨率直接 224×224 |
