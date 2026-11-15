#!/usr/bin/env bash
# switch_model.sh <name under infer/out> : restart the B70 policy server on that converted checkpoint.
NAME=$1; A=/root/adam-data/infer
[ -f $A/out/$NAME/model.safetensors ] || { echo "no such model: $NAME"; ls $A/out; exit 1; }
if docker exec adam-client pgrep -f "examples/teleavatar_v2/main.py" >/dev/null 2>&1; then echo "model is in use right now - stop the grasp first"; exit 2; fi
docker stop adam-serve >/dev/null 2>&1; sleep 2
cd $A/openpi-xpu-env
OPENPI_DIR=$A/openpi OUTPUT_DIR=$A/out XPU_CACHE_DIR=$A/cache OPENPI_DATA_HOME=$A/assets HF_HOME=$A/hf ZE_AFFINITY_MASK=0 \
DOCKER_RUN_EXTRA="--name adam-serve --cpuset-cpus=2,3 -p 8000:8000 -v $A/out/$NAME:/ckpt:ro" nohup bash scripts/run.sh python scripts/serve_policy.py --env TELEAVATAR --warmup --rtc.enabled --rtc.mode TRAINED policy:checkpoint --policy.config pi05_teleavatar_v2_chassis --policy.dir /ckpt --policy.pytorch-device xpu --policy.pytorch-compile-mode default > /root/adam-data/serve.log 2>&1 &
for i in $(seq 1 50); do grep -q -e "server listening" -e Traceback /root/adam-data/serve.log && break; sleep 5; done
grep -e Warmup -e listening -e Error /root/adam-data/serve.log | cut -c1-120
grep -q "server listening" /root/adam-data/serve.log && { echo "$NAME" > $A/current_model.txt; echo "SWITCHED $NAME"; } || { echo "FAILED"; exit 3; }
