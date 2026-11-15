#!/usr/bin/env bash
# build_ds.sh <name> "<prompt>" : convert all bags -> <name>_raw, classify, drop bad episodes -> <name>
NAME=$1; TASK=$2; D=/root/adam-data/datasets
IMG=rosbag2lerobot:0.2.0-20261030; PY=/opt/conda/envs/rosbag2lerobot/bin/python
/root/adam-data/tools/convert_all.sh ${NAME}_raw "$TASK" > /root/adam-data/convert_${NAME}.log 2>&1
tail -3 /root/adam-data/convert_${NAME}.log
docker run --rm --user 0:0 --entrypoint $PY -v /root/adam-data:/w $IMG /w/tools/classify.py /w/datasets/${NAME}_raw
DROP=$(python3 -c "import json;print(' '.join(map(str,json.load(open('$D/${NAME}_raw.clean.json'))['summary']['drop_indices'])))")
rm -rf $D/$NAME; cp -r $D/${NAME}_raw $D/$NAME
if [ -n "$DROP" ]; then
  docker run --rm --user 0:0 -w /workspace/rosbag_to_dataset_TA2 -v /root/adam-data/r2d:/workspace/rosbag_to_dataset_TA2 -v $D:/ds --entrypoint $PY $IMG \
    scripts/delete_wrong_episodes.py --dataset /ds/$NAME --episode-indices $DROP 2>&1 | tail -4
fi
python3 -c "import json;d=json.load(open('$D/$NAME/meta/info.json'));print('FINAL episodes',d['total_episodes'],'frames',d['total_frames'])"
ls $D/$NAME/videos/chunk-000/observation.images.head_camera | wc -l; du -sh $D/$NAME
echo BUILD_DONE
