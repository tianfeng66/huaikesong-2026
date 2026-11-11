#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gb-sync — 工作区增量同步：查变更、分批提交、推送到 GitHub。

目的：让异地的队友/设备随时 git pull 就能看到最新进展，不用等攒一大堆再推。

用法：
    python scripts/sync.py                    # 拉取 → 分批提交 → 推送
    python scripts/sync.py --dry-run          # 只看会做什么，不动仓库
    python scripts/sync.py -n 3               # 每批 3 个文件（默认 5）
    python scripts/sync.py -m "队伍档案"      # 自定义提交信息前缀
    python scripts/sync.py --watch            # 常驻，每 120 秒同步一次
    python scripts/sync.py --no-pull          # 跳过拉取（离线场景）

退出码：0 成功或无事可做｜1 出错｜2 冲突，需人工处理
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 永不参与同步的路径（.gitignore 之外再加一道保险）
SKIP_PREFIXES = (".workbuddy/", ".git/")
# 单文件超过这个大小就警告（GitHub 单文件硬上限 100 MB）
LARGE_FILE_MB = 20

OK, FAIL, CONFLICT = 0, 1, 2


class SyncError(Exception):
    pass


def log(msg: str = "") -> None:
    print(msg, flush=True)


def git(*args: str, check: bool = True) -> str:
    """跑一条 git 命令，返回 stdout。"""
    proc = subprocess.run(
        ["git", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise SyncError(f"git {' '.join(args)} 失败：{detail}")
    return proc.stdout


def git_probe(*args: str) -> tuple[bool, str]:
    proc = subprocess.run(
        ["git", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode == 0, (proc.stdout or proc.stderr).strip()


def repo_root() -> Path:
    ok, out = git_probe("rev-parse", "--show-toplevel")
    if not ok:
        raise SyncError("当前目录不是 git 仓库")
    return Path(out)


def current_branch() -> str:
    ok, out = git_probe("rev-parse", "--abbrev-ref", "HEAD")
    if not ok or not out:
        raise SyncError("取不到当前分支")
    return out


def upstream_of(branch: str) -> str | None:
    ok, out = git_probe("rev-parse", "--abbrev-ref", f"{branch}@{{u}}")
    return out if ok and out else None


def changed_files() -> list[str]:
    """未提交的变更（含新增、修改、删除、未跟踪）。"""
    raw = git("status", "--porcelain=v1", "-z", "--untracked-files=all")
    if not raw:
        return []
    tokens = raw.split("\0")
    paths: list[str] = []
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        if len(entry) < 4:
            i += 1
            continue
        code, path = entry[:2], entry[3:]
        if code[0] in ("R", "C"):  # 重命名/复制：下一个 token 是原路径
            i += 1
        if not path.startswith(SKIP_PREFIXES):
            paths.append(path)
        i += 1
    return paths


def ahead_count(branch: str, upstream: str) -> int:
    ok, out = git_probe("rev-list", "--count", f"{upstream}..{branch}")
    if not ok or not out.isdigit():
        return 0
    return int(out)


def fmt_size(path: Path) -> str:
    try:
        size = path.stat().st_size
    except OSError:
        return ""
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


def chunk(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def commit_message(prefix: str, files: list[str]) -> str:
    names = [Path(f).name for f in files]
    if len(names) <= 3:
        detail = "、".join(names)
    else:
        detail = "、".join(names[:3]) + f" 等 {len(names)} 个文件"
    return f"{prefix}: {detail}"


def pull(branch: str, dry_run: bool) -> bool:
    """fetch + 必要时 rebase。返回是否成功。"""
    if dry_run:
        log("[dry-run] git fetch --prune && 落后则 git pull --rebase --autostash")
        return True

    ok, err = git_probe("fetch", "--prune", "origin")
    if not ok:
        log(f"  ! fetch 失败（可能是离线）：{err.splitlines()[0] if err else '未知'}")
        return True  # 离线不阻断本地提交

    upstream = upstream_of(branch)
    if not upstream:
        log(f"  · 分支 {branch} 尚无上游，跳过拉取")
        return True

    ok, out = git_probe("rev-list", "--count", f"{branch}..{upstream}")
    behind = int(out) if ok and out.isdigit() else 0
    if behind == 0:
        log("  · 无远端新提交")
        return True

    log(f"  · 落后 {behind} 个提交，执行 rebase 同步")
    proc = subprocess.run(
        ["git", "pull", "--rebase", "--autostash", "origin", branch],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        git_probe("rebase", "--abort")
        log("  ! rebase 冲突，已中止并回到同步前状态。请手动解决后重跑。")
        return False
    log("  · rebase 完成")
    return True


def push(branch: str, dry_run: bool) -> bool:
    if dry_run:
        log(f"[dry-run] git push origin {branch}")
        return True
    ok, err = git_probe("push", "origin", branch)
    if ok:
        return True
    # 可能远端有新提交：rebase 后重试一次
    log("  · push 被拒，尝试先 rebase 再推")
    proc = subprocess.run(
        ["git", "pull", "--rebase", "--autostash", "origin", branch],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        git_probe("rebase", "--abort")
        log("  ! rebase 冲突，已中止")
        return False
    ok, err = git_probe("push", "origin", branch)
    if not ok:
        log(f"  ! push 仍失败：{err.splitlines()[0] if err else '未知'}")
        return False
    return True


def sync_once(args) -> int:
    root = repo_root()
    os.chdir(root)
    branch = current_branch()
    stamp = datetime.now().strftime("%H:%M:%S")
    log(f"[{stamp}] 仓库 {root.name}｜分支 {branch}")

    if not args.no_pull:
        if not pull(branch, args.dry_run):
            return CONFLICT

    upstream = upstream_of(branch)
    pending = changed_files()
    ahead = ahead_count(branch, upstream) if upstream else 0

    if not pending and ahead == 0:
        log("  · 本地与远端一致，无事可做\n")
        return OK

    if pending:
        log(f"  · 待提交 {len(pending)} 个文件")
        oversized = [p for p in pending if (root / p).exists() and (root / p).stat().st_size > LARGE_FILE_MB * 1024 * 1024]
        for p in oversized:
            log(f"  ! 大文件警告：{p}（{fmt_size(root / p)}），GitHub 单文件 >100 MB 会被拒")
        for batch in chunk(pending, args.batch_size):
            msg = commit_message(args.message, batch)
            if args.dry_run:
                log(f"[dry-run] 提交批次（{len(batch)} 个）：{msg}")
                for f in batch:
                    log(f"           + {f}")
                continue
            git("add", "-A", "--", *batch)
            ok, err = git_probe("commit", "-m", msg)
            if not ok:
                log(f"  ! 提交失败：{err.splitlines()[0] if err else '未知'}")
                return FAIL
            log(f"  ✓ {msg}")
    elif ahead:
        log(f"  · 本地领先 {ahead} 个提交，无需新提交")

    if not push(branch, args.dry_run):
        log("  ! 已提交但未推送，下次运行会自动重试\n")
        return FAIL

    if not args.dry_run:
        upstream = upstream_of(branch)
        remain = ahead_count(branch, upstream) if upstream else 0
        status = "已推送" if remain == 0 else f"仍领先 {remain}"
        log(f"  ✓ {status}\n")
    return OK


def main() -> int:
    p = argparse.ArgumentParser(
        description="工作区增量同步：分批提交并推送到 GitHub",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-n", "--batch-size", type=int, default=5, help="每批提交的文件数（默认 5）")
    p.add_argument("-m", "--message", default="sync", help="提交信息前缀（默认 sync）")
    p.add_argument("--dry-run", action="store_true", help="只打印计划，不改动仓库")
    p.add_argument("--no-pull", action="store_true", help="跳过 fetch/rebase")
    p.add_argument("--watch", action="store_true", help="常驻轮询同步")
    p.add_argument("--interval", type=int, default=120, help="watch 模式的间隔秒数（默认 120）")
    args = p.parse_args()

    if args.batch_size < 1:
        log("--batch-size 至少为 1")
        return FAIL

    if not shutil.which("git"):
        log("找不到 git，先装 Git 并确保在 PATH 里")
        return FAIL

    if not args.watch:
        try:
            return sync_once(args)
        except SyncError as exc:
            log(f"! {exc}")
            return FAIL

    log(f"watch 模式启动，每 {args.interval}s 同步一次，Ctrl+C 退出")
    while True:
        try:
            sync_once(args)
        except SyncError as exc:
            log(f"! {exc}")
        except KeyboardInterrupt:
            log("已退出")
            return OK
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            log("已退出")
            return OK


if __name__ == "__main__":
    sys.exit(main())
