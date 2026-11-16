#!/usr/bin/env bash
# switch_model.sh <name under infer/out> : restart the B70 policy server on that converted checkpoint.
#   v1 (adam_v1b_14508_pytorch) starts the teammate's optimised server (computation-graph replay, validated for this checkpoint only);
#   any other model starts the official server. If the optimised start fails, the official server is started instead.
# Test without touching the live server:  CT=adam-serve-test PORT= MASK=1 CPUS=8,9 switch_model.sh <name>   (then: docker rm -f adam-serve-test)
NAME=$1; A=/root/adam-data/infer; CT=${CT:-adam-serve}; MASK=${MASK:-0}; CPUS=${CPUS:-2,3}; PORT=${PORT-8000}
LOG=/root/adam-data/serve.log; [ "$CT" = adam-serve ] || LOG=/root/adam-data/$CT.log
EDGE_LIVE=/root/adam-data/edge-live-20261115-Wx4Rn6; EDGE_GRAPH=/root/adam-data/pi05-267-rnOcfO/release
[ -f $A/out/$NAME/model.safetensors ] || { echo "no such model: $NAME"; ls $A/out; exit 1; }
if [ "$CT" = adam-serve ] && docker exec adam-client pgrep -f "examples/teleavatar_v2/main.py" >/dev/null 2>&1; then echo "model is in use right now - stop the grasp first"; exit 2; fi
ARGS="--env TELEAVATAR --warmup --rtc.enabled --rtc.mode TRAINED policy:checkpoint --policy.config pi05_teleavatar_v2_chassis --policy.dir /ckpt --policy.pytorch-device xpu --policy.pytorch-compile-mode default"
launch() {   # $1 = edge | plain
  docker rm -f $CT >/dev/null 2>&1; sleep 2
  local extra="--name $CT --cpuset-cpus=$CPUS ${PORT:+-p $PORT:8000} -v $A/out/$NAME:/ckpt:ro" entry="scripts/serve_policy.py"
  if [ "$1" = edge ]; then
    extra="$extra -v $EDGE_LIVE:/edge:ro -v $EDGE_GRAPH:/edge_graph:ro -e EDGE_VISION_BATCH=1 -e EDGE_TORCH_RESIZE=1 -e EDGE_TRAINED_GRAPH=1"; entry="/edge_graph/budget_entry.py"
  fi
  cd $A/openpi-xpu-env
  OPENPI_DIR=$A/openpi OUTPUT_DIR=$A/out XPU_CACHE_DIR=$A/cache OPENPI_DATA_HOME=$A/assets HF_HOME=$A/hf ZE_AFFINITY_MASK=$MASK \
  DOCKER_RUN_EXTRA="$extra" nohup bash scripts/run.sh python $entry $ARGS > $LOG 2>&1 &
  for i in $(seq 1 60); do grep -q -e "server listening" -e Traceback $LOG && break; sleep 5; done
  grep -e Warmup -e listening -e Error $LOG | cut -c1-120
  grep -q "server listening" $LOG
}
MODE=plain; [ "$NAME" = adam_v1b_14508_pytorch ] && [ -f $EDGE_GRAPH/budget_entry.py ] && [ -d $EDGE_LIVE ] && MODE=edge
launch $MODE || { [ $MODE = edge ] && { echo "optimised server did not start, using the official one"; MODE=plain; launch plain; }; } || { echo "FAILED"; exit 3; }
[ "$CT" = adam-serve ] && echo "$NAME" > $A/current_model.txt
echo "SWITCHED $NAME ($MODE)"
