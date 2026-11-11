#!/usr/bin/env bash
# scan_lan.sh — 在内网里找那台"不知道 IP"的机器。
# 用法：./scan_lan.sh 192.168.1.0/24
#
# 优先用 nmap（信息最全）；没有 nmap 就退回 ping 扫描 + 22 端口探测。

set -uo pipefail

CIDR="${1:-}"
[[ -n "$CIDR" ]] || { echo "用法：$0 <网段，如 192.168.1.0/24>"; exit 2; }
BASE="$(echo "$CIDR" | cut -d/ -f1 | awk -F. '{print $1"."$2"."$3}')"

say() { printf "\033[1;32m==>\033[0m %s\n" "$*"; }

say "扫描 $CIDR"

if command -v nmap >/dev/null; then
  say "存活主机："
  nmap -sn "$CIDR" 2>/dev/null | awk '/Nmap scan report/{ip=$NF} /MAC Address/{printf "  %-16s %s\n", ip, $0}' | head -60
  echo
  say "开 22 端口的主机："
  nmap -p22 --open "$CIDR" 2>/dev/null | awk '/Nmap scan report/{ip=$NF} /22\/tcp/{printf "  %-16s ssh 开放\n", ip}'
else
  say "没装 nmap，用 ping 扫（较慢）"
  for i in $(seq 1 254); do
    ip="$BASE.$i"
    ( ping -c1 -W1 "$ip" >/dev/null 2>&1 && echo "$ip" ) &
  done | sort -t. -k4 -n > /tmp/_alive.txt
  wait
  say "存活主机（$(wc -l < /tmp/_alive.txt) 台）："
  while read -r ip; do
    if timeout 1 bash -c "echo > /dev/tcp/$ip/22" 2>/dev/null; then
      printf "  %-16s ssh 开放  %s\n" "$ip" "$(getent hosts "$ip" | awk '{print $2}')"
    else
      printf "  %-16s\n" "$ip"
    fi
  done < /tmp/_alive.txt
fi

echo
say "mDNS 主机名（若是 Ubuntu 桌面版，直接 ssh 名字.local 更快）："
if command -v avahi-browse >/dev/null; then
  timeout 5 avahi-browse -rt _ssh._tcp 2>/dev/null | awk -F';' '/^=/{printf "  %-28s %s\n", $4, $8}' | sort -u
else
  echo "  （未装 avahi-utils，可 apt install avahi-utils）"
fi
