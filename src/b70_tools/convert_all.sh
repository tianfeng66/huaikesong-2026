#!/usr/bin/env bash
# convert_all.sh <dataset_name> "<task prompt>" : convert every bag in /root/adam-data/bags into one LeRobot dataset
NAME=$1; TASK=$2
OUT=/root/adam-data/datasets; mkdir -p $OUT
[ -e $OUT/$NAME ] && { echo "exists: $OUT/$NAME"; exit 2; }
docker run --rm --user 0:0 --device /dev/dri --group-add "$(stat -c %g /dev/dri/renderD128)" \
  -e LIBVA_DRIVER_NAME=iHD -e R2L_VIDEO_BACKEND=vaapi -e HOME=/tmp --shm-size=8g \
  -w /workspace/rosbag_to_dataset_TA2 \
  -v /root/adam-data/r2d:/workspace/rosbag_to_dataset_TA2 \
  -v /root/adam-data/bags:/data/rosbags:ro -v $OUT:/workspace/hf_lerobot \
  rosbag2lerobot:0.2.0-20261030 \
  python scripts/convert_rosbag_to_lerobot.py --multibag --input_directory /data/rosbags \
    --output "$NAME" --fps 45 --head_resolution 960x480 --wrist_resolution 1280x400 \
    --task "$TASK" --verbose
echo "EXIT $?"
python3 -c "import json;d=json.load(open('$OUT/$NAME/meta/info.json'));print('episodes',d['total_episodes'],'frames',d['total_frames'])"
du -sh $OUT/$NAME
