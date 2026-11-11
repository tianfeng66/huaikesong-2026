#!/usr/bin/env bash
# autorun.sh — 目标 Linux 上的唯一入口。插上 U 盘，跑这一条：
#
#   sudo bash autorun.sh [--hostname 名字] [--authkey tskey-auth-xxx] [--no-ssh]
#
# 做三件事：装 Tailscale（静态二进制，免 apt 免依赖）→ 开 SSH → 加公钥。
# 幂等，可重复执行；不改动与接入无关的系统配置。

set -u

KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
HOSTNAME_NEW=""
AUTHKEY=""
DO_SSH=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --hostname) HOSTNAME_NEW="${2:-}"; shift 2 ;;
    --authkey)  AUTHKEY="${2:-}"; shift 2 ;;
    --no-ssh)   DO_SSH=0; shift ;;
    -h|--help)  sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "未知参数：$1"; exit 2 ;;
  esac
done

if [[ $EUID -ne 0 ]]; then
  echo "需要 root。请用：sudo bash autorun.sh"
  exit 1
fi

ok()   { printf "  \033[1;32m✓\033[0m %s\n" "$*"; }
info() { printf "  \033[1;36m·\033[0m %s\n" "$*"; }
bad()  { printf "  \033[1;31m!\033[0m %s\n" "$*"; }
head_() { printf "\n\033[1m%s\033[0m\n" "$*"; }

TARGET_USER="${SUDO_USER:-root}"
REPORT=()

head_ "1/5 环境"
info "系统：$( (. /etc/os-release 2>/dev/null && echo "$PRETTY_NAME") || uname -s)"
info "内核：$(uname -r)｜用户：$TARGET_USER"
case "$(uname -m)" in
  x86_64|amd64) ARCH=amd64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) bad "不支持的架构 $(uname -m)"; exit 3 ;;
esac
info "架构：$ARCH"

if [[ -n "$HOSTNAME_NEW" ]]; then
  hostnamectl set-hostname "$HOSTNAME_NEW" 2>/dev/null || echo "$HOSTNAME_NEW" > /etc/hostname
  grep -q "$HOSTNAME_NEW" /etc/hosts || echo "127.0.1.1 $HOSTNAME_NEW" >> /etc/hosts
  ok "主机名 → $HOSTNAME_NEW"
fi

head_ "2/5 SSH 服务"
if [[ $DO_SSH -eq 1 ]]; then
  if systemctl is-active --quiet ssh 2>/dev/null || systemctl is-active --quiet sshd 2>/dev/null; then
    ok "sshd 已在运行"
  elif dpkg -s openssh-server >/dev/null 2>&1; then
    systemctl enable --now ssh 2>/dev/null || systemctl enable --now sshd 2>/dev/null
    ok "openssh-server 已装，已启动"
  elif command -v sshd >/dev/null 2>&1; then
    ok "sshd 存在但未启动（系统非 systemd？手动起）"
  else
    info "系统未预装 sshd，跳过（Tailscale SSH 可替代，见第 4 步）"
  fi

  if [[ -f "$KIT_DIR/keys/authorized_keys" ]]; then
    UHOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
    install -d -m 700 -o "$TARGET_USER" -g "$TARGET_USER" "$UHOME/.ssh" 2>/dev/null || true
    cat "$KIT_DIR/keys/authorized_keys" >> "$UHOME/.ssh/authorized_keys" 2>/dev/null || true
    sort -u "$UHOME/.ssh/authorized_keys" -o "$UHOME/.ssh/authorized_keys" 2>/dev/null || true
    chmod 600 "$UHOME/.ssh/authorized_keys" 2>/dev/null || true
    chown "$TARGET_USER":"$TARGET_USER" "$UHOME/.ssh/authorized_keys" 2>/dev/null || true
    ok "公钥已写入 $TARGET_USER"
  fi
fi

head_ "3/5 防火墙"
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw allow 22/tcp >/dev/null 2>&1 && ok "ufw 放行 22/tcp"
elif command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
  firewall-cmd --permanent --add-service=ssh >/dev/null 2>&1
  firewall-cmd --reload >/dev/null 2>&1 && ok "firewalld 放行 ssh"
else
  info "未检测到活动防火墙，跳过"
fi

head_ "4/5 Tailscale"
TS_BIN=""
if command -v tailscale >/dev/null 2>&1; then
  TS_BIN="$(command -v tailscale)"
  ok "系统已有 tailscale"
elif [[ -f "$KIT_DIR/bin/$ARCH/tailscale" ]]; then
  install -m755 "$KIT_DIR/bin/$ARCH/tailscale" "$KIT_DIR/bin/$ARCH/tailscaled" /usr/local/bin/ 2>/dev/null \
    || { cp -f "$KIT_DIR/bin/$ARCH/tailscale" /usr/local/bin/ && cp -f "$KIT_DIR/bin/$ARCH/tailscaled" /usr/local/bin/ && chmod 755 /usr/local/bin/tailscale /usr/local/bin/tailscaled; }
  TS_BIN=/usr/local/bin/tailscale
  ok "已从 U 盘安装 tailscale"
else
  bad "kit 里没有 $ARCH 的 tailscale 二进制"
fi

if [[ -n "$TS_BIN" ]]; then
  if [[ ! -e /dev/net/tun ]]; then
    bad "没有 /dev/net/tun，容器环境需 --privileged 或挂载该设备"
  fi

  if systemctl list-unit-files 2>/dev/null | grep -q '^tailscaled.service'; then
    systemctl enable --now tailscaled >/dev/null 2>&1 && ok "tailscaled 服务已启动"
  elif command -v systemctl >/dev/null 2>&1; then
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
    chmod 644 /etc/systemd/system/tailscaled.service
    systemctl daemon-reload
    systemctl enable --now tailscaled >/dev/null 2>&1 && ok "已创建并启动 tailscaled 服务"
  else
    mkdir -p /var/lib/tailscale
    ( setsid /usr/local/bin/tailscaled --state=/var/lib/tailscale/tailscaled.state \
        >/var/log/tailscaled.log 2>&1 & ) && ok "非 systemd 环境，已后台启动 tailscaled"
  fi

  sleep 2
  if "$TS_BIN" status >/dev/null 2>&1; then
    ok "已在线：$("$TS_BIN" ip -4 2>/dev/null | head -1)"
  else
    HN="${HOSTNAME_NEW:-$(hostname)}"
    if [[ -n "$AUTHKEY" ]]; then
      if "$TS_BIN" up --authkey="$AUTHKEY" --hostname="$HN" --ssh --accept-routes; then
        ok "已加入 tailnet，主机名 $HN"
      else
        bad "加入 tailnet 失败（检查 authkey 是否过期、能否访问 controlplane.tailscale.com）"
      fi
    else
      info "未提供 authkey，走交互登录（下面会出现一个 URL，浏览器打开授权即可）"
      "$TS_BIN" up --hostname="$HN" --ssh --accept-routes
    fi
  fi
fi

head_ "5/5 收尾"
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target >/dev/null 2>&1 \
  && ok "已禁用休眠（防止远程断连）" || info "休眠策略未改"
command -v tmux >/dev/null 2>&1 || info "建议后续装 tmux（长任务保活）"

# ---------- 汇总 ----------
head_ "可用入口"
LAN_IPS="$(ip -4 -o addr show scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1)"
[[ -n "$LAN_IPS" ]] && while read -r ip; do echo "    LAN   $ip"; done <<< "$LAN_IPS" || true
if [[ -n "$TS_BIN" ]]; then
  TS_IP="$("$TS_BIN" ip -4 2>/dev/null | head -1)"
  [[ -n "$TS_IP" ]] && echo "    TS    $TS_IP  (推荐)"
fi
cat <<EOF

  登录用户名：$TARGET_USER
  推荐：ssh ${HOSTNAME_NEW:-$(hostname)}

EOF

# ---------- 回执（写回 U 盘，事后可查） ----------
STAMP="$(date '+%Y-%m-%d %H:%M:%S')"
RECEIPT="$KIT_DIR/RECEIPT.txt"
{
  echo "时间：$STAMP"
  echo "主机：$(hostname)"
  echo "系统：$( (. /etc/os-release 2>/dev/null && echo "$PRETTY_NAME") || uname -s)"
  echo "用户：$TARGET_USER"
  echo "LAN：$(echo "$LAN_IPS" | tr '\n' ' ')"
  [[ -n "$TS_BIN" ]] && echo "TS：$("$TS_BIN" ip -4 2>/dev/null | head -1)"
} >> "$RECEIPT" 2>/dev/null && echo "  回执已写入 U 盘 RECEIPT.txt" || true
echo
