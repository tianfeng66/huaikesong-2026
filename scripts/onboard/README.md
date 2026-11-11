# 现场接入手册：把一台陌生 Linux 变成可 SSH 的 Agent 节点

> 场景：主办方/合作方扔给你一台 Linux（偶尔 Windows）做本地训练，没配网、没开 SSH、你不知道 IP。
> 目标：**最短时间**拿到一个稳定、可远程操作、能被 Agent 接管的入口。
> 原则：能提前做的绝不现场做；能走公网穿透的不赌内网。

---

## 0. 结论先行：按这个顺序试

| 顺序 | 条件 | 做法 | 耗时 |
|---|---|---|---|
| **① 提前** | 活动前能联系到对方 | 发一条命令让他跑（见 §1） | 0 分钟（现场） |
| **② 有外网** | 机器能上网 | Tailscale 一条命令加入你的 tailnet | 2 分钟 |
| **③ 只有内网** | 同交换机/路由器，无外网 | 网线直连 + 静态 IP + mDNS `hostname.local` | 5–10 分钟 |
| **④ 完全离线** | 无外网、无 DHCP | U 盘离线包（`.deb`）+ 静态 IP | 15 分钟 |
| **⑤ 无屏无网无 USB** | 物理都摸不到 | 做不了。找现场工作人员，别硬试 | — |

**为什么优先 Tailscale 而不是内网 SSH**：场馆 Wi-Fi 普遍开 AP 隔离（client isolation），同网段互相 ping 不通；有些还做 NAT 后随机端口。内网方案在赛场上的失败率远高于你的预期，而 Tailscale 只要机器能出网（80/443）就能穿透，拿到固定 `100.x.y.z`，跨天跨设备不变。

---

## 1. 最快的方法：让对方提前跑一条命令

复制这段发给对方（Ubuntu / Debian / 大部分发行版通用，30 秒）：

```bash
curl -fsSL https://tailscale.com/install.sh | sh && \
sudo tailscale up --authkey=tskey-auth-XXXX --hostname=ta2-node1 --ssh --accept-routes
```

跑完你在自己机器的 tailnet 里直接 `ssh ta2-node1`（或 `tailscale ssh ta2-node1`），**不需要知道对方 IP、不需要内网、不需要对方开 sshd**（`--ssh` 用的是 Tailscale SSH）。

> 提前在 Tailscale 后台建一个 **reusable + pre-authorized + 带 tag 的 authkey**，有效期设到活动结束。别用一次性 key，现场会不够用。

---

## 2. 现场：有屏有外网 → 2 分钟

前提：能接显示器键盘，或对方能帮你敲命令。

```bash
# 1) 装 tailscale（有网就有它）
curl -fsSL https://tailscale.com/install.sh | sh

# 2) 加入 tailnet，主机名固定成你能记住的
sudo tailscale up --authkey=tskey-auth-XXXX --hostname=ta2-node1 --ssh --accept-routes

# 3) 看状态
tailscale status
```

拿到 `100.x.y.z` 之后，你这边：

```bash
ssh <对方用户名>@ta2-node1     # tailnet 内 DNS 直接解析
```

**同时把 sshd 也开起来**（Tailscale SSH 够用，但有些工具链只认 22 端口）：

```bash
sudo apt install -y openssh-server
sudo systemctl enable --now ssh
sudo ufw allow 22/tcp 2>/dev/null || true
```

---

## 3. 现场：只有内网（无外网 / 不通公网）

### 3.1 先判断到底有没有网

```bash
ip -4 addr show | grep inet          # 有没有拿到 IP
ip route | grep default              # 有没有默认网关
ping -c2 223.5.5.5                   # 能不能出网
```

- 有 `192.168.x.x` + 默认网关 + ping 通 → 有外网，走 §2
- 有 IP 但 ping 不通 → 内网可用、公网被封。走 §3.2 内网直连
- 什么都没有（只有 `169.254.x.x`）→ 无 DHCP，走 §3.3 静态 IP

### 3.2 内网直连（同一交换机/路由器）

**不知道 IP 时，先用 mDNS 试**（Ubuntu 桌面版默认带 avahi，成功率比你想的高）：

```bash
# 在你自己机器上
ssh <用户名>@<对方主机名>.local
# 或先扫一遍服务
avahi-browse -rt _ssh._tcp
```

**mDNS 不通就扫网段**（用本仓库的 `scan_lan.sh`）：

```bash
./scan_lan.sh 192.168.1.0/24
```

扫到候选 IP 后逐个试 22 端口，或看主机名：

```bash
nmap -sn 192.168.1.0/24        # 存活主机 + MAC（看厂商）
nmap -p22 --open 192.168.1.0/24
```

> 路由器后台的 DHCP 客户端列表是最快的——如果拿得到管理员密码。手机连同一个 Wi-Fi，用 Fing 这类 App 扫也行。

### 3.3 网线直连 + 静态 IP（没有路由器也能通）

一根网线，两端都配同网段静态地址。**在对方机器上**：

```bash
# 看网卡名
nmcli device status

# 配静态 IP（网卡名换成实际的，如 enp3s0）
sudo nmcli con add type ethernet ifname enp3s0 con-name direct \
  ipv4.method manual ipv4.addresses 192.168.50.2/24
sudo nmcli con up direct
```

**在你自己的机器上**（同样一根线的另一端）：`192.168.50.1/24`。

然后 `ssh <用户名>@192.168.50.2`。

> 没有 nmcli（Server 精简版）就用 `ip addr add 192.168.50.2/24 dev enp3s0; ip link set enp3s0 up`，重启后失效，现场够用。

---

## 4. 现场：完全离线，连 sshd 都没装

Ubuntu **桌面版默认不装 openssh-server**，这是最容易卡住的点——`apt install` 又要网。解法：U 盘离线包。

### 4.1 出发前在任意 Ubuntu 上做（一次性，5 分钟）

```bash
./prep_usb.sh /media/usb/ta2kit          # 24.04 默认；22.04 加 --release 22.04
```

产出目录结构：

```
ta2kit/
├── join.sh                 # 目标机一键引导
├── debs/                   # openssh-server 及全部依赖 .deb
├── bin/tailscale           # 静态二进制（amd64 + arm64）
├── bin/tailscaled
├── keys/authorized_keys    # 你的公钥
└── README.txt              # 插上就能照着做
```

### 4.2 现场在目标机上

```bash
cd /media/$USER/ta2kit
sudo ./join.sh --hostname ta2-node1
```

`join.sh` 会做：装 sshd（离线 dpkg）→ 写 authorized_keys → 配防火墙 → 装 tailscale（离线解包 + systemd）→ 打印所有可用 IP。

---

## 5. 从"能 SSH"到"Agent 可接管"

能登进去只是第一步。要让它变成你的 Agent 节点，还差四件事：

```bash
# 1) 免密登录（把你本机公钥追加过去）
ssh-copy-id <用户名>@ta2-node1

# 2) 长任务不中断：装 tmux（现场训练必然要挂后台）
sudo apt install -y tmux htop

# 3) 断电/断网不丢进程：关键训练用 tmux + 日志落盘
tmux new -s train 'python train.py 2>&1 | tee -a ~/train.log'

# 4) IDE：VS Code Remote-SSH 或 code-server
#    有网：curl -fsSL https://code-server.dev/install.sh | sh
#    VS Code 本地装 Remote - SSH 插件，直接连 ta2-node1 即可
```

**Agent 侧**（Claude Code / Codex 等）装在目标机上，靠 SSH 进去用 tmux 保活；或本地跑 Agent、通过 SSH 执行命令。两种都行，区别是断线后前者继续跑。

**sudo 策略**：Agent 需要装依赖就得 sudo。建议现场写一条最小授权，别开全局免密：

```bash
echo "$USER ALL=(ALL) NOPASSWD:/usr/bin/apt,/usr/bin/apt-get,/usr/bin/dpkg,/usr/bin/systemctl" \
  | sudo tee /etc/sudoers.d/agent-ops
```

### Windows 机器（少数情况）

管理员 PowerShell 一行开 SSH：

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Set-Service sshd -StartupType Automatic; Start-Service sshd
New-NetFirewallRule -Name sshd -DisplayName 'OpenSSH' -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22
```

Tailscale：`winget install -e --id tailscale.tailscale`，然后 `tailscale up --authkey=... --hostname=win-node1`。

> 注意 `Add-WindowsCapability` 默认从 Windows Update 拉包，没网会失败。离线要用 FoD ISO，现场基本别指望——Windows 机器优先纯 Tailscale。

---

## 6. 现场坑位表

| 现象 | 原因 | 处理 |
|---|---|---|
| 同网段 ping 不通 | Wi-Fi AP 隔离 | 换有线，或直接 Tailscale |
| `ssh hostname.local` 解析失败 | 无 avahi / Windows 无 mDNS | 装 `avahi-daemon`，或用 IP |
| `Connection refused` | sshd 没装/没起 | `systemctl status ssh`，离线用 U 盘包 |
| `Permission denied` | 用户名猜错 | 让对方 `whoami`；Ubuntu 安装时建的用户名 |
| apt 全部超时 | 只有内网无外网源 | 离线 `.deb`，或配内网镜像 |
| Tailscale 连不上 | 场馆封 UDP 41641 | 它自动回落到 443（DERP），确认能访问 `controlplane.tailscale.com` |
| 机器休眠断连 | 桌面版默认挂起 | `sudo systemctl mask sleep.target suspend.target hibernate.target` |
| IP 每天变 | DHCP 租约 | 固定用 Tailscale 名，别记 IP |

---

## 7. 和 TA2 训练的关系（为什么这事重要）

TA2 的训练/推理侧硬要求：**Ubuntu 22.04 + ROS 2 Humble + NVIDIA 驱动（nvh265dec 硬解）+ CUDA 12.6+**。

所以现场那台"本地训练机"必须满足：

```bash
lsb_release -a          # 22.04
nvidia-smi              # 有卡、驱动正常
nvcc --version          # CUDA 12.6+
```

**如果这三条不满足，别浪费时间在那台机器上装环境**——48 小时装不完 ROS 2 + CUDA + openpi。直接反馈给主办方换机器，或退到"采集在真机侧、训练在云端"。

先跑 `nvidia-smi`，再看网。**顺序反了会浪费一小时。**
