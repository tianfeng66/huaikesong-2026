#!/usr/bin/env bash
# deploy_model.sh <run_id> <exp_name> <final_step> <out_name> : wait for the A100 run to finish, pull params, convert to PyTorch,
# then restart the B70 policy server on the new checkpoint. Log: /root/adam-data/deploy_<out_name>.log
RUN=$1; EXP=$2; STEP=$3; NAME=$4; A=/root/adam-data/infer
SSHA="ssh -i /root/adam-data/.k/team_key -p 20102 -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@120.92.140.190"
until $SSHA "curl -s -m10 127.0.0.1:8081/api/jobs/current" 2>/dev/null | grep -q -e '"state":"done"' -e '"state":"failed"' -e '"state":"error"' -e '"active":false'; do sleep 60; done
echo "$(date +%T) training ended: $($SSHA "curl -s -m10 127.0.0.1:8081/api/jobs/current" | head -c 200)"
$SSHA "ls /outputs/checkpoints/pi05_teleavatar_v2_chassis/$EXP/" ; $SSHA "test -d /outputs/checkpoints/pi05_teleavatar_v2_chassis/$EXP/$STEP/params" || { echo "NO CHECKPOINT $STEP"; exit 1; }
echo > /root/adam-data/pull_ckpt.log
/root/adam-data/tools/pull_ckpt.sh $EXP $STEP >> /root/adam-data/pull_ckpt.log 2>&1; tail -2 /root/adam-data/pull_ckpt.log
grep -q DONE /root/adam-data/pull_ckpt.log || { echo PULL_FAILED; exit 1; }
CK=/root/adam-data/ckpt/$EXP/$STEP
cd $A/openpi-xpu-env
OPENPI_DIR=$A/openpi OUTPUT_DIR=$A/out XPU_CACHE_DIR=$A/cache OPENPI_DATA_HOME=$A/assets HF_HOME=$A/hf XPU=0 GPUS=none \
DOCKER_RUN_EXTRA="--name adam-convert -e JAX_PLATFORMS=cpu -v $CK:/jax:ro" \
bash scripts/run.sh python examples/convert_jax_model_to_pytorch.py --checkpoint-dir /jax --config-name pi05_teleavatar_v2_chassis --output-path /outputs/$NAME --precision bfloat16 2>&1 | tail -3
src=$(ls $A/out/$NAME/assets | grep -v checkout | head -1); [ -e $A/out/$NAME/assets/checkout_224_plus_no_scan_224 ] || ln -s "$src" $A/out/$NAME/assets/checkout_224_plus_no_scan_224
ls -la $A/out/$NAME $A/out/$NAME/assets | head -12
[ -f $A/out/$NAME/model.safetensors ] || { echo CONVERT_FAILED; exit 1; }
echo "$(date +%T) CONVERTED"
echo FETCH_DONE
