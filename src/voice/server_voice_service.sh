#!/bin/sh
set -eu
VOICE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export PYTHONPATH="/root/breeze-b70-test/asr-robot/b70_asr_linux_pkgs:$VOICE_DIR/dialogue_py312_linux:$VOICE_DIR${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -u "$VOICE_DIR/agent/server_voice_service.py"
