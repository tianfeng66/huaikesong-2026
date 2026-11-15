#!/usr/bin/env bash
# pull_batch.sh <since ISO e.g. 2026-11-15T14> <name> : pull completed recordings (>= 60 s, any quality flag) made since <since>,
# then convert them into datasets/<name>_raw and run the 4-step / two-hand filter. Log: /root/adam-data/batch_<name>.log
SINCE=$1; NAME=$2; A=/root/adam-data; R=http://192.168.31.27:5173/api/v1; RATE=${RATE:-11M}
IMG=rosbag2lerobot:0.2.0-20261030; PY=/opt/conda/envs/rosbag2lerobot/bin/python; TASK="Pick up the red sandbag."
cd $A/bags
ids=$(curl -s -m 10 $R/records | python3 -c "
import json,sys
for x in sorted(json.load(sys.stdin)['data']['records'],key=lambda x:x['created_at']):
    if x['created_at']>='$SINCE' and x['status']=='completed' and x['duration']>=60: print(x['record_id'])")
echo "to fetch: $(echo $ids | wc -w)"
for id in $ids; do
  [ -f "$id/metadata.yaml" ] && { echo "$(date +%T) have $id"; continue; }
  echo "$(date +%T) fetch $id"
  curl -s -m 10 -X POST $R/records/$id/downloads >/dev/null
  for i in $(seq 1 100); do curl -s -m 8 $R/records/$id/downloads/latest | grep -q '"ready_to_download":true' && break; sleep 3; done
  if curl -s -C - --limit-rate $RATE -m 7200 -o $id.zip $R/records/$id/download && python3 -c "import zipfile;zipfile.ZipFile('$id.zip').extractall('.')"; then
    rm -f $id.zip; echo "$(date +%T) ok $id $(du -sh $id | cut -f1)"
  else echo "$(date +%T) FAIL $id"; fi
done
echo "$(date +%T) PULL_DONE"
rm -rf $A/bags_$NAME; mkdir -p $A/bags_$NAME
for id in $ids; do [ -f $A/bags/$id/metadata.yaml ] && cp -al $A/bags/$id $A/bags_$NAME/; done
ls $A/bags_$NAME
rm -rf $A/datasets/${NAME}_raw
docker run --rm --user 0:0 --device /dev/dri --group-add "$(stat -c %g /dev/dri/renderD128)" \
  -e LIBVA_DRIVER_NAME=iHD -e R2L_VIDEO_BACKEND=vaapi -e HOME=/tmp --shm-size=8g -w /workspace/rosbag_to_dataset_TA2 \
  -v $A/r2d:/workspace/rosbag_to_dataset_TA2 -v $A/bags_$NAME:/data/rosbags:ro -v $A/datasets:/workspace/hf_lerobot $IMG \
  python scripts/convert_rosbag_to_lerobot.py --multibag --input_directory /data/rosbags --output ${NAME}_raw --fps 45 \
    --head_resolution 960x480 --wrist_resolution 1280x400 --task "$TASK" --verbose > $A/convert_${NAME}.log 2>&1
echo "$(date +%T) convert exit $?"
python3 -c "import json;d=json.load(open('$A/datasets/${NAME}_raw/meta/info.json'));print('RAW episodes',d['total_episodes'],'frames',d['total_frames'])"
docker run --rm --user 0:0 --entrypoint $PY -v $A:/w $IMG /w/tools/classify_v2.py /w/datasets/${NAME}_raw > $A/classify_${NAME}.log 2>&1
echo "$(date +%T) BATCH_DONE"
