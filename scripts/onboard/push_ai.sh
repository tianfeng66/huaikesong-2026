#!/usr/bin/env bash
# push_ai.sh — 在队长本机跑：把 Claude Code 一键推到远端节点（B70 / 云端训练机）。
#
# 做的事：本机提取接入配置（settings.json 的 env 块）→ 连同 CC 离线二进制与
# bootstrap_ai.sh 一起 scp 到目标机 → 远端执行 → 校验 claude --version。
# 凭据全程只走 SSH 加密通道；临时文件（本机/远端）跑完即删，不落仓库。
#
# 用法：
#   ./push_ai.sh user@192.168.x.x        # B70 现场（组内局域网 IP）
#   ./push_ai.sh hk-b70                  # 配好 ~/.ssh/config 别名后
#   ./push_ai.sh hk-b70 --no-settings    # 只装程序，不动配置
#   ./push_ai.sh hk-b70 --online         # 不带离线二进制，远端在线装（国内可能不通）
#   ./push_ai.sh hk-b70 --bin <路径>     # 指定离线二进制（默认找本仓 dist/claude-linux-x64）

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
DEFAULT_BIN="$REPO_DIR/dist/claude-linux-x64"

HOST=""
BIN="$DEFAULT_BIN"
SETTINGS=1
ONLINE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bin) BIN="${2:-}"; shift 2 ;;
    --no-settings) SETTINGS=0; shift ;;
    --online) ONLINE=1; shift ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) HOST="$1"; shift ;;
  esac
done

[[ -n "$HOST" ]] || { echo "用法：$0 [user@]host [--bin 路径] [--no-settings] [--online]"; exit 2; }

say() { printf "\033[1;32m==>\033[0m %s\n" "$*"; }
bad() { printf "\033[1;31m[!]\033[0m %s\n" "$*"; }

TMP_LOCAL="$(mktemp -d)"
trap 'rm -rf "$TMP_LOCAL"' EXIT

# ---------- 1. 本地准备 ----------
REMOTE_ARGS=""
if [[ "$ONLINE" -eq 0 ]]; then
  if [[ -f "$BIN" ]]; then
    say "离线二进制：$BIN（$(du -h "$BIN" | cut -f1)）"
    REMOTE_ARGS="--bin /tmp/cc_claude_linux"
  else
    bad "找不到离线二进制 $BIN —— 改用 --online 或先用 dist/ 里的下载脚本"
    exit 3
  fi
else
  say "在线安装模式（claude.ai 若不可达会失败）"
fi

if [[ "$SETTINGS" -eq 1 ]]; then
  SRC_SETTINGS="$HOME/.claude/settings.json"
  if [[ ! -f "$SRC_SETTINGS" ]]; then
    bad "本机没有 $SRC_SETTINGS，跳过配置推送（远端要自己登录）"
    SETTINGS=0
  elif ! command -v jq >/dev/null 2>&1; then
    bad "本机没装 jq，无法提取配置。brew install jq 或 --no-settings"
    exit 3
  elif jq -e '(.env.ANTHROPIC_BASE_URL // "") | length > 0' "$SRC_SETTINGS" >/dev/null 2>&1; then
    jq '{env: ((.env // {}) + {"DISABLE_AUTOUPDATER": "1"})}' "$SRC_SETTINGS" > "$TMP_LOCAL/cc_settings.json"
    chmod 600 "$TMP_LOCAL/cc_settings.json"
    say "已提取接入配置（中转地址 + 令牌，不回显）"
    REMOTE_ARGS="$REMOTE_ARGS --settings-file /tmp/cc_settings.json"
  else
    bad "settings.json 里没有 env.ANTHROPIC_BASE_URL（不是中转接入？），跳过配置推送"
    SETTINGS=0
  fi
fi

# ---------- 2. 传输 ----------
say "传 bootstrap_ai.sh → $HOST:/tmp/"
scp -q "$SCRIPT_DIR/bootstrap_ai.sh" "$HOST:/tmp/cc_bootstrap_ai.sh"
[[ "$SETTINGS" -eq 1 ]] && scp -q "$TMP_LOCAL/cc_settings.json" "$HOST:/tmp/cc_settings.json"
if [[ "$ONLINE" -eq 0 ]]; then
  say "传 CC 离线二进制（300MB 级，局域网约 10~30 秒，请耐心）"
  scp -q "$BIN" "$HOST:/tmp/cc_claude_linux"
fi

# ---------- 3. 远端执行 ----------
say "远端执行安装"
ssh "$HOST" "bash /tmp/cc_bootstrap_ai.sh $REMOTE_ARGS; RC=\$?; rm -f /tmp/cc_bootstrap_ai.sh /tmp/cc_settings.json /tmp/cc_claude_linux; exit \$RC"

# ---------- 4. 校验 ----------
say "校验远端 claude"
if ssh "$HOST" 'export PATH="$HOME/.local/bin:$PATH"; claude --version' 2>/dev/null; then
  say "完成。上机第一步：ssh $HOST 然后 tmux new -s dev && claude"
else
  bad "claude --version 失败，上机看输出排查"
  exit 4
fi
