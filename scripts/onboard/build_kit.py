#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_kit.py — 制作"接入 U 盘"的工具包（可在 Windows / macOS / Linux 上跑）。

产出目录结构：
    <out>/autorun.sh            目标机唯一入口（sudo bash autorun.sh）
    <out>/README.txt            两行说明，打印出来贴在 U 盘上
    <out>/bin/<arch>/tailscale  Tailscale 静态二进制（免安装、免依赖）
    <out>/bin/<arch>/tailscaled
    <out>/keys/authorized_keys  你的公钥（首登免密用）
    <out>/KIT_INFO.txt          构建信息

设计取舍：
- 不依赖 .deb：静态二进制跨发行版通用，Ubuntu 22.04 / 24.04 / Debian / 麒麟都能跑
- 不依赖 sshd：Tailscale SSH 内置，装不上 sshd 也能登
- 不依赖执行位：FAT32/exFAT 会丢权限，统一用 `sudo bash autorun.sh` 调用
- 换行强制 LF：Windows 上写脚本最容易踩 CRLF 的坑

用法：
    python build_kit.py --out E:/ta2kit
    python build_kit.py --out /media/usb/ta2kit --arch both
"""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import sys
import tarfile
import urllib.request
from datetime import datetime
from pathlib import Path

TS_INDEX = "https://pkgs.tailscale.com/stable/"
UA = {"User-Agent": "Mozilla/5.0 (kit-builder)"}


def log(msg: str) -> None:
    print(msg, flush=True)


def fetch(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def latest_version() -> str:
    html = fetch(TS_INDEX).decode("utf-8", "replace")
    versions = re.findall(r"tailscale_(\d+\.\d+\.\d+)_amd64\.tgz", html)
    if not versions:
        raise RuntimeError("取不到 Tailscale 版本号，检查网络或代理")
    return max(versions, key=lambda v: tuple(int(x) for x in v.split(".")))


def install_arch(out: Path, version: str, arch: str) -> bool:
    name = f"tailscale_{version}_{arch}.tgz"
    url = TS_INDEX + name
    dest = out / "bin" / arch
    dest.mkdir(parents=True, exist_ok=True)

    log(f"  下载 {name}")
    try:
        blob = fetch(url, timeout=180)
    except Exception as exc:
        log(f"  ! 下载失败：{exc}")
        return False

    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
        members = [m for m in tf.getmembers() if Path(m.name).name in ("tailscale", "tailscaled")]
        if len(members) < 2:
            log("  ! 压缩包里没找到 tailscale/tailscaled")
            return False
        for m in members:
            f = tf.extractfile(m)
            if not f:
                continue
            target = dest / Path(m.name).name
            target.write_bytes(f.read())
            target.chmod(0o755)
    log(f"  ✓ {arch}: {dest}")
    return True


def write(path: Path, text: str) -> None:
    """强制 UTF-8 + LF，避免 Windows 上写出 CRLF 导致 bash 报错。"""
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def default_pubkey() -> str | None:
    home = Path.home()
    for cand in ("id_ed25519.pub", "id_rsa.pub", "id_ecdsa.pub"):
        p = home / ".ssh" / cand
        if p.is_file():
            return p.read_text(encoding="utf-8", errors="replace").strip()
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="制作接入 U 盘工具包")
    ap.add_argument("--out", required=True, help="输出目录（U 盘根目录下的 ta2kit）")
    ap.add_argument("--arch", default="amd64", choices=["amd64", "arm64", "both"], help="目标机架构")
    ap.add_argument("--key", help="公钥路径（默认找 ~/.ssh/id_*.pub）")
    ap.add_argument("--ai-bin", help="Claude Code 离线二进制（linux-x64），拷进 kit 的 ai/ 目录")
    args = ap.parse_args()

    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    log(f"目标目录：{out}")
    version = latest_version()
    log(f"Tailscale 最新稳定版：{version}")

    arches = ["amd64", "arm64"] if args.arch == "both" else [args.arch]
    ok_arches = [a for a in arches if install_arch(out, version, a)]

    (out / "keys").mkdir(exist_ok=True)
    pub = Path(args.key).read_text(encoding="utf-8").strip() if args.key else default_pubkey()
    if pub:
        write(out / "keys" / "authorized_keys", pub + "\n")
        log("  ✓ 已打包公钥（首登免密）")
    else:
        log("  · 没找到公钥，首登需要密码（不影响使用）")

    # 复制 autorun.sh（与本脚本同目录）
    src = Path(__file__).parent / "autorun.sh"
    if src.is_file():
        write(out / "autorun.sh", src.read_text(encoding="utf-8", errors="replace"))
        log("  ✓ autorun.sh")
    else:
        log("  ! 找不到 autorun.sh，请与本脚本放在同一目录")

    # 复制 bootstrap_ai.sh + AI 离线二进制（冷启动第二跳：有 AI）
    src_ai = Path(__file__).parent / "bootstrap_ai.sh"
    if src_ai.is_file():
        write(out / "bootstrap_ai.sh", src_ai.read_text(encoding="utf-8", errors="replace"))
        log("  ✓ bootstrap_ai.sh")
    if args.ai_bin:
        ai_src = Path(args.ai_bin).expanduser().resolve()
        if ai_src.is_file():
            ai_dir = out / "ai"
            ai_dir.mkdir(exist_ok=True)
            dest_bin = ai_dir / ai_src.name
            shutil.copy2(ai_src, dest_bin)
            dest_bin.chmod(0o755)
            log(f"  ✓ AI 离线二进制 ai/{ai_src.name}（bootstrap_ai.sh 自动发现）")
        else:
            log(f"  ! --ai-bin 文件不存在：{ai_src}")

    write(
        out / "README.txt",
        f"""接入 U 盘 · 使用说明
========================================
构建时间：{datetime.now():%Y-%m-%d %H:%M}
Tailscale 版本：{version}

在目标 Linux 上（插上 U 盘后打开终端）：

    cd /media/$USER/*/ta2kit   # 或 cd /run/media/$USER/<U盘名>/ta2kit
    sudo bash autorun.sh

可选参数：
    sudo bash autorun.sh --hostname ta2-node1
    sudo bash autorun.sh --authkey tskey-auth-XXXX

跑完后终端会打印一串地址，照着 ssh 即可。
本 U 盘只做三件事：装 Tailscale、开 SSH、加公钥。不改系统其它配置。

要装 Claude Code（离线，国内现场推荐）：
    bash bootstrap_ai.sh --bin ai/claude-linux-x64
配置走中转接入时再加：--settings-file cc_settings.json（由队长本机 push_ai.sh 生成）
""",
    )

    write(
        out / "KIT_INFO.txt",
        f"built_at={datetime.now().isoformat(timespec='seconds')}\n"
        f"tailscale={version}\narches={','.join(ok_arches) or 'none'}\n"
        f"pubkey={'yes' if pub else 'no'}\n",
    )

    log("")
    log("完成。U 盘内容：")
    total = 0
    for p in sorted(out.rglob("*")):
        if p.is_file():
            size = p.stat().st_size
            total += size
            depth = len(p.relative_to(out).parts) - 1
            log(f"  {'  ' * depth}{p.name:<18} {size / 1024 / 1024:6.1f} MB")
    log(f"  合计 {total / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
