#!/usr/bin/env bash
# join.sh — 在目标 Linux 上一键引导：SSH 可登、Tailscale 可用、IP 打印出来。
# 幂等：重复执行不会破坏已有配置。
#
# 用法：
#   sudo ./join.sh --hostname ta2-node1 [--authkey tskey-auth-xxx] [--no-tailscale]
#
# 需要在 U 盘 kit 目录下运行（debs/、bin/、keys/ 与之同级）。

set -euo pipefail

HOSTNAME_NEW=""
AUTHKEY=""
DO_TAILSCALE=1
KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --hostname) HOSTNAME_NEW="$2"; shift 2 ;;
    --authkey)  AUTHKEY="$2"; shift 2 ;;
    --no-tailscale) DO_TAILSCALE=0; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "未知参数：$1"; exit 2 ;;
  esac
done

[[ $EUID -eq 0 ]] || { echo "请用 sudo 运行"; exit 1; }

say() { printf "\033[1;32m==>\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m[!]\033[0m %s\n" "$*"; }

# ---------- 1. 基本信息 ----------
say "系统：$(. /etc/os-release 2>/dev/null && echo "$PRETTY_NAME" || uname -a)"
say "当前用户：${SUDO_USER:-root}｜现有主机名：$(hostname)"

if [[ -n "$HOSTNAME_NEW" ]]; then
  hostnamectl set-hostname "$HOSTNAME_NEW" 2>/dev/null || echo "$HOSTNAME_NEW" > /etc/hostname
  grep -q "127.0.1.1" /etc/hosts || echo "127.0.1.1 $HOSTNAME_NEW" >> /etc/hosts
  say "主机名已设为 $HOSTNAME_NEW"
fi

# ---------- 2. 装 openssh-server ----------
if dpkg -s openssh-server >/dev/null 2>&1; then
  say "openssh-server 已安装"
else
  if compgen -G "$KIT_DIR/debs/*.deb" >/dev/null; then
    say "从离线包安装 openssh-server（$(ls "$KIT_DIR"/debs/*.deb | wc -l) 个包）"
    dpkg -i "$KIT_DIR"/debs/*.deb || apt-get -f install -y || warn "部分依赖未满足，见上方输出"
  elif command -v apt-get >/dev/null; then
    say "尝试在线安装 openssh-server"
    apt-get update -qq && apt-get install -y openssh-server || { warn "在线安装失败，需要离线包"; exit 3; }
  elif command -v dnf >/dev/null; then
    dnf install -y openssh-server
  elif command -v pacman >/dev/null; then
    pacman -S --noconfirm openssh
  else
    warn "无法自动安装 sshd，请手动处理"; exit 3
  fi
fi

systemctl enable --now ssh 2>/dev/null || systemctl enable --now sshd 2>/dev/null || true
systemctl is-active --quiet ssh 2>/dev/null || systemctl is-active --quiet sshd 2>/dev/null \
  && say "sshd 运行中" || warn "sshd 未运行，检查 systemctl status ssh"

# ---------- 3. 公钥 ----------
TARGET_USER="${SUDO_USER:-root}"
HOME_DIR="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
if [[ -f "$KIT_DIR/keys/authorized_keys" ]]; then
  install -d -m 700 -o "$TARGET_USER" -g "$TARGET_USER" "$HOME_DIR/.ssh"
  cat "$KIT_DIR/keys/authorized_keys" >> "$HOME_DIR/.ssh/authorized_keys"
  sort -u "$HOME_DIR/.ssh/authorized_keys" -o "$HOME_DIR/.ssh/authorized_keys"
  chmod 600 "$HOME_DIR/.ssh/authorized_keys"
  chown "$TARGET_USER:$TARGET_USER" "$HOME_DIR/.ssh/authorized_keys"
  say "已写入 $(wc -l < "$HOME_DIR/.ssh/authorized_keys") 条公钥给 $TARGET_USER"
else
  warn "kit 里没有 keys/authorized_keys，首登仍需密码"
fi

# ---------- 4. 防火墙 ----------
if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw allow 22/tcp >/dev/null && say "ufw 已放行 22/tcp"
elif command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; then
  firewall-cmd --permanent --add-service=ssh >/dev/null && firewall-cmd --reload >/dev/null
  say "firewalld 已放行 ssh"
fi

# ---------- 5. Tailscale ----------
if [[ $DO_TAILSCALE -eq 1 ]]; then
  if command -v tailscale >/dev/null; then
    say "tailscale 已安装"
  elif [[ -x "$KIT_DIR/bin/tailscale" ]]; then
    say "从 U 盘安装 tailscale（离线）"
    install -m755 "$KIT_DIR/bin/tailscale" "$KIT_DIR/bin/tailscaled" /usr/local/bin/ 2>/dev/null \
      || { install -m755 "$KIT_DIR/bin/tailscale" /usr/local/bin/; }
    cat > /etc/systemd/system/tailscaled.service <<'UNIT'
[Unit]
Description=Tailscale node agent
After=network-pre.target
Wants=network-pre.target

[Service]
ExecStartPre=/usr/local/bin/tailscaled --cleanup
ExecStart=/usr/local/bin/tailscaled
Restart=on-failure
StateDirectory=tailscale
RuntimeDirectory=tailscale
CacheDirectory=tailscale

[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload
    systemctl enable --now tailscaled
  elif command -v apt-get >/dev/null && curl -fsSL --max-time 5 https://tailscale.com/install.sh >/dev/null 2>&1; then
    say "在线安装 tailscale"
    curl -fsSL https://tailscale.com/install.sh | sh
  else
    warn "无 tailscale 可用（离线且 kit 未带），跳过"
    DO_TAILSCALE=0
  fi

  if [[ $DO_TAILSCALE -eq 1 ]]; then
    if [[ -n "$AUTHKEY" ]]; then
      tailscale up --authkey="$AUTHKEY" --hostname="${HOSTNAME_NEW:-$(hostname)}" --ssh --accept-routes \
        && say "已加入 tailnet"
    else
      warn "未提供 --authkey。手动执行：tailscale up --ssh --accept-routes"
    fi
  fi
fi

# ---------- 6. 其它常用件 ----------
command -v tmux >/dev/null || (apt-get install -y tmux >/dev/null 2>&1 || true)

# ---------- 7. 汇总 ----------
echo
say "可用地址："
ip -4 -o addr show scope global | awk '{printf "    LAN  %-16s (%s)\n", $4, $2}'
command -v tailscale >/dev/null && tailscale ip -4 2>/dev/null | sed 's/^/    TS   /'
echo
say "用 ${TARGET_USER} 用户名登录。若 22 端口不通，先 tailscale status 确认已上线。"
