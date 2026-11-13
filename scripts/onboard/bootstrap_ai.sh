#!/usr/bin/env bash
# bootstrap_ai.sh — 冷启动第二跳：在目标 Linux 上装好 Claude Code 并写好接入配置。
#
# 分工：autorun.sh 解决"能 SSH、能联网"（第一跳），本脚本解决"有 AI"（第二跳）。
# 普通用户即可运行，不需要 sudo（CC 装在 ~/.local）。
#
# 用法（在目标机上）：
#   bash bootstrap_ai.sh                                   # 有外网：官方脚本在线装
#   bash bootstrap_ai.sh --bin ai/claude-linux-x64         # 无外网：用 U 盘离线二进制（国内现场推荐）
#   bash bootstrap_ai.sh --bin ai/claude-linux-x64 --settings-file cc_settings.json
#   bash bootstrap_ai.sh --env-file cc.env                 # KEY=VALUE 格式的接入配置
#
# 注意：不带 --settings-file/--env-file 时只装不配，首次跑 claude 会要求登录
# anthropic 官方账号——国内网络大概率不通。队长机器务必带配置文件。

set -u

KIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
BIN=""
SETTINGS_FILE=""
ENV_FILE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bin) BIN="${2:-}"; shift 2 ;;
    --settings-file) SETTINGS_FILE="${2:-}"; shift 2 ;;
    --env-file) ENV_FILE="${2:-}"; shift 2 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "未知参数：$1"; exit 2 ;;
  esac
done

ok()   { printf "  \033[1;32m✓\033[0m %s\n" "$*"; }
info() { printf "  \033[1;36m·\033[0m %s\n" "$*"; }
bad()  { printf "  \033[1;31m!\033[0m %s\n" "$*"; }

echo "== bootstrap_ai：装 Claude Code =="
info "系统：$( (. /etc/os-release 2>/dev/null && echo "$PRETTY_NAME") || uname -s)｜用户：$(whoami)"

# ---------- 1. 安装 ----------
export PATH="$HOME/.local/bin:$PATH"

if command -v claude >/dev/null 2>&1; then
  ok "claude 已存在：$(claude --version 2>/dev/null | head -1)"
else
  # 未指定 --bin 时，自动找 kit 目录里的离线二进制
  if [[ -z "$BIN" && -f "$KIT_DIR/ai/claude-linux-x64" ]]; then
    BIN="$KIT_DIR/ai/claude-linux-x64"
    info "自动发现离线二进制：$BIN"
  fi

  if [[ -n "$BIN" ]]; then
    if [[ ! -f "$BIN" ]]; then
      bad "离线二进制不存在：$BIN"; exit 3
    fi
    TMPDIR_CC="$(mktemp -d)"
    cp -f "$BIN" "$TMPDIR_CC/claude"
    chmod +x "$TMPDIR_CC/claude"
    ok "离线安装中（版本 $( "$TMPDIR_CC/claude" --version 2>/dev/null | awk '{print $1}' )）"
    if "$TMPDIR_CC/claude" install >/dev/null 2>&1; then
      ok "claude install 完成"
    else
      mkdir -p "$HOME/.local/bin"
      cp -f "$TMPDIR_CC/claude" "$HOME/.local/bin/claude"
      ok "已直接放置到 ~/.local/bin/claude"
    fi
    rm -rf "$TMPDIR_CC"
  else
    info "无离线二进制，走官方在线安装（国内网络可能不通，失败就用 --bin）"
    if curl -fsSL --max-time 30 https://claude.ai/install.sh 2>/dev/null | bash; then
      ok "在线安装完成"
    else
      bad "在线安装失败（claude.ai 不可达？）。离线装：把 U 盘里 ai/claude-linux-x64 传过来后 --bin 指定"
      exit 3
    fi
  fi
fi

command -v claude >/dev/null 2>&1 || bad "PATH 里没有 claude，尝试：export PATH=\$HOME/.local/bin:\$PATH"

# ---------- 2. 接入配置 ----------
echo "== 接入配置 =="
CONF_DIR="$HOME/.claude"
mkdir -p "$CONF_DIR"

write_settings() { # $1 = 完整 settings JSON 文本
  if [[ -f "$CONF_DIR/settings.json" ]]; then
    cp -f "$CONF_DIR/settings.json" "$CONF_DIR/settings.json.bak.$(date +%s)"
    info "已备份原 settings.json"
  fi
  printf '%s\n' "$1" > "$CONF_DIR/settings.json"
  chmod 600 "$CONF_DIR/settings.json"
  ok "已写入 $CONF_DIR/settings.json"
}

if [[ -n "$SETTINGS_FILE" ]]; then
  [[ -f "$SETTINGS_FILE" ]] || { bad "配置文件不存在：$SETTINGS_FILE"; exit 3; }
  write_settings "$(cat "$SETTINGS_FILE")"
elif [[ -n "$ENV_FILE" ]]; then
  [[ -f "$ENV_FILE" ]] || { bad "env 文件不存在：$ENV_FILE"; exit 3; }
  BASE_URL="$(grep -E '^ANTHROPIC_BASE_URL=' "$ENV_FILE" | head -1 | cut -d= -f2- | tr -d '"' | tr -d "'")"
  TOKEN="$(grep -E '^ANTHROPIC_AUTH_TOKEN=' "$ENV_FILE" | head -1 | cut -d= -f2- | tr -d '"' | tr -d "'")"
  if [[ -z "$BASE_URL" || -z "$TOKEN" ]]; then
    bad "env 文件里缺 ANTHROPIC_BASE_URL 或 ANTHROPIC_AUTH_TOKEN"; exit 3
  fi
  JSON="{\"env\":{\"ANTHROPIC_BASE_URL\":\"$BASE_URL\",\"ANTHROPIC_AUTH_TOKEN\":\"$TOKEN\",\"DISABLE_AUTOUPDATER\":\"1\"}}"
  if command -v python3 >/dev/null 2>&1; then
    JSON="$(printf '%s' "$JSON" | python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); print(json.dumps(d, ensure_ascii=False, indent=2))')"
  fi
  write_settings "$JSON"
else
  info "未提供配置（--settings-file / --env-file）。若走中转接入，务必补一步；否则 claude 首次启动会要官方登录。"
fi

# ---------- 3. 校验 ----------
echo "== 校验 =="
if command -v claude >/dev/null 2>&1; then
  ok "claude 可用：$(claude --version 2>/dev/null | head -1)"
else
  bad "claude 未就绪，检查上方输出"
  exit 4
fi

cat <<'NEXT'

下一步：
    tmux new -s dev      # 长任务先开 tmux，断线不丢
    claude               # 进入 Claude Code
PATH 若不识别：export PATH="$HOME/.local/bin:$PATH"（bootstrap 已临时加过）
NEXT
