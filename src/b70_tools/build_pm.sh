#!/usr/bin/env bash
# build_pm.sh : wait for the afternoon pull, convert only the 11-15 13:xx bags, classify with the 4-step rules.
A=/root/adam-data; NAME=adam_v2a; TASK="Pick up the red sandbag."; IMG=rosbag2lerobot:0.2.0-20261030; PY=/opt/conda/envs/rosbag2lerobot/bin/python
L0=$(grep -n "RESTART" $A/sync.log | tail -1 | cut -d: -f1)
until tail -n +$L0 $A/sync.log | grep -q "sync done"; do sleep 20; done
tail -n +$L0 $A/sync.log | grep -E "ok|FAIL"
rm -rf $A/bags_pm; mkdir -p $A/bags_pm
for d in $A/bags/rec_20261115_13*/; do [ -f $d/metadata.yaml ] && cp -al $d $A/bags_pm/; done
ls $A/bags_pm
rm -rf $A/datasets/${NAME}_raw
docker run --rm --user 0:0 --device /dev/dri --group-add "$(stat -c %g /dev/dri/renderD128)" \
  -e LIBVA_DRIVER_NAME=iHD -e R2L_VIDEO_BACKEND=vaapi -e HOME=/tmp --shm-size=8g -w /workspace/rosbag_to_dataset_TA2 \
  -v $A/r2d:/workspace/rosbag_to_dataset_TA2 -v $A/bags_pm:/data/rosbags:ro -v $A/datasets:/workspace/hf_lerobot $IMG \
  python scripts/convert_rosbag_to_lerobot.py --multibag --input_directory /data/rosbags --output ${NAME}_raw --fps 45 \
    --head_resolution 960x480 --wrist_resolution 1280x400 --task "$TASK" --verbose > $A/convert_${NAME}.log 2>&1
echo "convert exit $?"; tail -2 $A/convert_${NAME}.log
python3 -c "import json;d=json.load(open('$A/datasets/${NAME}_raw/meta/info.json'));print('RAW episodes',d['total_episodes'],'frames',d['total_frames'])"
docker run --rm --user 0:0 --entrypoint $PY -v $A:/w $IMG /w/tools/classify_v2.py /w/datasets/${NAME}_raw
echo PM_BUILD_DONE
