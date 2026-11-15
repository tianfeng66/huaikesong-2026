#!/usr/bin/env bash
# Wait for pull_ckpt DONE, then convert JAX -> PyTorch (bf16, CPU) and link norm-stats asset dir.
A=/root/adam-data/infer; CK=/root/adam-data/ckpt/v1b_1114_grasp453/14508; NAME=adam_v1b_14508_pytorch
until grep -q -e DONE -e INCOMPLETE /root/adam-data/pull_ckpt.log; do sleep 20; done
grep -q DONE /root/adam-data/pull_ckpt.log || { echo PULL_FAILED; exit 1; }
cd $A/openpi-xpu-env
OPENPI_DIR=$A/openpi OUTPUT_DIR=$A/out XPU_CACHE_DIR=$A/cache OPENPI_DATA_HOME=$A/assets HF_HOME=$A/hf XPU=0 GPUS=none \
DOCKER_RUN_EXTRA="--name adam-convert -e JAX_PLATFORMS=cpu -v $CK:/jax:ro" \
bash scripts/run.sh python examples/convert_jax_model_to_pytorch.py --checkpoint-dir /jax --config-name pi05_teleavatar_v2_chassis --output-path /outputs/$NAME --precision bfloat16
echo "convert exit $?"
ls -la $A/out/$NAME $A/out/$NAME/assets
src=$(ls $A/out/$NAME/assets | head -1)
[ -e $A/out/$NAME/assets/checkout_224_plus_no_scan_224 ] || ln -s "$src" $A/out/$NAME/assets/checkout_224_plus_no_scan_224
ls -la $A/out/$NAME/assets; echo CONVERT_FINISHED
