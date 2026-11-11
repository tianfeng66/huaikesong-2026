#!/usr/bin/env bash
# prep_usb.sh — 在一台有网的 Ubuntu 上，制作离线接入 U 盘工具包。
# 用法：./prep_usb.sh /media/usb/ta2kit [--ssh-key ~/.ssh/id_ed25519.pub]
#
# 产出：
#   ta2kit/join.sh  debs/*.deb  bin/tailscale  bin/tailscaled  keys/authorized_keys  README.txt

set -euo pipefail

OUT="${1:-}"
KEY_SRC="${3:-$HOME/.ssh/id_ed25519.pub}"
[[ -n "$OUT" ]] || { echo "用法：$0 <输出目录> [--ssh-key 公钥路径]"; exit 2; }
[[ "$(uname -s)" == "Linux" ]] || { echo "请在 Linux 上运行（要下载 .deb 包）"; exit 2; }

say() { printf "\033[1;32m==>\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m[!]\033[0m %s\n" "$*"; }

ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
REL="$(. /etc/os-release && echo "$VERSION_ID")"
mkdir -p "$OUT"/{debs,bin,keys}
say "目标系统基线：Ubuntu $REL / $ARCH（.deb 与目标机大版本必须一致）"

# ---------- 1. openssh-server 及其依赖 ----------
say "下载 openssh-server 离线包"
sudo apt-get update -qq
sudo apt-get install -y --reinstall --download-only openssh-server >/dev/null
sudo cp -n /var/cache/apt/archives/*.deb "$OUT/debs/" 2>/dev/null || true
say "已收集 $(find "$OUT/debs" -name '*.deb' | wc -l) 个 deb 包"

# ---------- 2. tailscale 静态二进制 ----------
say "下载 tailscale 静态二进制"
TS_TGZ="$(curl -fsS https://pkgs.tailscale.com/stable/ | grep -oE "tailscale_[0-9.]+_${ARCH}\.tgz" | head -1)"
if [[ -n "$TS_TGZ" ]]; then
  curl -fsSL "https://pkgs.tailscale.com/stable/$TS_TGZ" -o "/tmp/$TS_TGZ"
  tar -xzf "/tmp/$TS_TGZ" -C /tmp
  install -m755 /tmp/tailscale_*/tailscale /tmp/tailscale_*/tailscaled "$OUT/bin/"
  say "tailscale 版本：$($OUT/bin/tailscale version | head -1)"
else
  warn "未取到 tailscale 静态包，跳过（现场只能在线装）"
fi

# ---------- 3. 公钥 ----------
if [[ -f "$KEY_SRC" ]]; then
  cp "$KEY_SRC" "$OUT/keys/authorized_keys"
  say "已带公钥：$KEY_SRC"
else
  warn "没找到 $KEY_SRC，目标机首登仍需密码"
fi

# ---------- 4. 脚本与说明 ----------
cp "$(dirname "${BASH_SOURCE[0]}")/join.sh" "$OUT/join.sh"
chmod +x "$OUT/join.sh"

cat > "$OUT/README.txt" <<'EOF'
现场接入（在目标机上执行）：

  cd <U盘挂载点>/ta2kit
  sudo ./join.sh --hostname ta2-node1 --authkey tskey-auth-XXXX

没有 authkey 就先只开 SSH：

  sudo ./join.sh --hostname ta2-node1 --no-tailscale

之后在你自己机器上：ssh <用户名>@<IP>   或   ssh ta2-node1（tailnet 内）
EOF

echo
say "完成。U 盘内容："
find "$OUT" -maxdepth 2 -type f | sed "s|$OUT|  .|" | head -20
echo
say "体积：$(du -sh "$OUT" | cut -f1)"
