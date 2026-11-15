"""Sync voice agent + mission/ui integration files to B70 via Paramiko SFTP and verify."""

from __future__ import annotations

import argparse
import getpass
import os
import posixpath
import sys
from pathlib import Path

import paramiko

HOST = os.environ.get("B70_HOST", "192.168.31.214")
REMOTE_VOICE_ROOT = "/root/breeze-b70-test/server-voice/release-20261115"
REMOTE_UI_ROOT = "/root/adam-data/ui"

VOICE_FILES = [
    "pc_voice_loop.py",
    "server_voice_service.sh",
    "agent/__init__.py",
    "agent/agent_config.json",
    "agent/agent_config_zhenhuan.json",
    "agent/chat.py",
    "agent/config.py",
    "agent/core.py",
    "agent/memory.py",
    "agent/persona.py",
    "agent/robot_api.py",
    "agent/run_agent_turn.py",
    "agent/server_voice_service.py",
    "agent/skills.py",
    "agent/tts.py",
    "agent/validator.py",
]


def _mkdir_p(sftp: paramiko.SFTPClient, remote_dir: str) -> None:
    parts = [p for p in remote_dir.split("/") if p]
    cur = ""
    for part in parts:
        cur += "/" + part
        try:
            sftp.stat(cur)
        except OSError:
            sftp.mkdir(cur)


def _run_ssh(client: paramiko.SSHClient, cmd: str) -> tuple[int, str, str]:
    _, stdout, stderr = client.exec_command(cmd, timeout=20)
    rc = stdout.channel.recv_exit_status()
    return rc, stdout.read().decode("utf-8", errors="replace"), stderr.read().decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--restart-ui", action="store_true", help="restart B70 ui_server.py on port 18790")
    parser.add_argument("--dry-run-probe", action="store_true", help="run an offline dry-run intent+API probe on B70")
    args = parser.parse_args()

    password = os.environ.get("B70_PASSWORD")
    if not password:
        if sys.stdin.isatty():
            password = getpass.getpass(f"root@{args.host} password: ")
        else:
            raise SystemExit("B70_PASSWORD is not set in environment")

    voice_dir = Path(__file__).resolve().parent
    ws_dir = voice_dir.parent / "ta2-workspace"

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(args.host, username="root", password=password, timeout=10)
    try:
        sftp = client.open_sftp()
        _mkdir_p(sftp, f"{REMOTE_VOICE_ROOT}/agent")
        _mkdir_p(sftp, REMOTE_UI_ROOT)

        uploaded = 0
        for rel in VOICE_FILES:
            src = voice_dir / rel
            if not src.is_file():
                continue
            dst = posixpath.join(REMOTE_VOICE_ROOT, rel)
            _mkdir_p(sftp, posixpath.dirname(dst))
            sftp.put(str(src), dst)
            uploaded += 1
            print(f"[sync] {rel} -> {dst}")

        for src_rel, dst in [
            ("src/orchestrator/mission.py", posixpath.join(REMOTE_UI_ROOT, "mission.py")),
            ("src/ui/ui_server.py", posixpath.join(REMOTE_UI_ROOT, "ui_server.py")),
            ("src/nav/goto.py", "/root/adam-data/deploy/outputs/nav/goto.py"),
        ]:
            src = ws_dir / src_rel
            if src.is_file():
                sftp.put(str(src), dst)
                uploaded += 1
                print(f"[sync] ta2-workspace/{src_rel} -> {dst}")
        sftp.close()

        rc, out, err = _run_ssh(
            client,
            f"chmod +x {REMOTE_VOICE_ROOT}/server_voice_service.sh && "
            f"python3 -m py_compile {REMOTE_VOICE_ROOT}/agent/*.py {REMOTE_UI_ROOT}/mission.py {REMOTE_UI_ROOT}/ui_server.py",
        )
        if rc != 0:
            print(f"[error] remote compile failed:\n{out}\n{err}", file=sys.stderr)
            return rc
        print(f"[ok] uploaded {uploaded} files and verified remote py_compile")

        if args.restart_ui:
            _run_ssh(client, "pkill -f '[u]i_server.py' || true")
            launch_py = (
                "import subprocess, time; "
                f"log = open('{REMOTE_UI_ROOT}/ui.log', 'ab'); "
                f"subprocess.Popen(['python3', '{REMOTE_UI_ROOT}/ui_server.py', '18790'], "
                "stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True); "
                "time.sleep(0.8)"
            )
            rc, out, err = _run_ssh(
                client,
                f"python3 -c {launch_py!r} && ss -ltn | grep ':18790 ' || true",
            )
            print(f"[ui_server] rc={rc}\n{out.strip()}")
            if err.strip():
                print(err.strip(), file=sys.stderr)

        if args.dry_run_probe:
            probe_py = (
                "import sys; from pathlib import Path; "
                f"sys.path.insert(0, {REMOTE_VOICE_ROOT!r}); "
                "from agent.config import build_agent; from agent.core import Context; "
                "from agent.server_voice_service import WakeGate; "
                f"agent, mem, tts, cfg = build_agent(Path('{REMOTE_VOICE_ROOT}/agent/agent_config.json'), lambda *a, **kw: None); "
                "agent.robot_api.dry_run = True; "
                "gate = WakeGate('你好小B,小B你好,小B'); "
                "ok, text, _ = gate.check('小b你好，把沙包递给我'); "
                "ev = list(agent.respond(text, Context(session_id='probe', user_text=text))); "
                "print('WAKE:', ok, 'TEXT:', text); "
                "print('EVENTS:', [(e.kind, e.skill, e.source, e.text, e.data) for e in ev])"
            )
            rc, out, err = _run_ssh(
                client,
                f"PYTHONPATH=/root/breeze-b70-test/asr-robot/b70_asr_linux_pkgs:{REMOTE_VOICE_ROOT}/dialogue_py312_linux:{REMOTE_VOICE_ROOT} "
                f"python3 -c {probe_py!r}",
            )
            print(f"[dry-run-probe] rc={rc}\n{out.strip()}")
            if err.strip():
                print(err.strip(), file=sys.stderr)
            return rc
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
