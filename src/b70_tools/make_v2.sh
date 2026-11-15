#!/usr/bin/env bash
# make_v2.sh : after batch adam_v2b is classified -> per-hand datasets with hand-specific prompts -> merged adam_v2 -> upload to A100.
set -u
A=/root/adam-data; D=$A/datasets; IMG=rosbag2lerobot:0.2.0-20261030; PY=/opt/conda/envs/rosbag2lerobot/bin/python
R2D="docker run --rm --user 0:0 -w /workspace/rosbag_to_dataset_TA2 -v $A/r2d:/workspace/rosbag_to_dataset_TA2 -v $D:/ds --entrypoint $PY $IMG"
until grep -q BATCH_DONE $A/batch_adam_v2b.log; do sleep 15; done
RIGHT="Pick up the red sandbag with the right hand."; LEFT="Pick up the red sandbag with the left hand."
rm -rf $D/v2_parts $D/v2_tmp $D/adam_v2; mkdir -p $D/v2_parts $D/v2_tmp
part() {  # part <raw_name> <hand> <out_name>
  local raw=$1 hand=$2 out=$3
  local drop=$(python3 -c "
import json
d=json.load(open('$D/${raw}.clean.json'))
print(' '.join(str(r['ep']) for r in d['episodes'] if not (r['keep'] and r['hand']=='$hand')))")
  local keep=$(python3 -c "
import json
d=json.load(open('$D/${raw}.clean.json')); print(sum(1 for r in d['episodes'] if r['keep'] and r['hand']=='$hand'))")
  echo "$raw $hand keep=$keep"
  [ "$keep" = "0" ] && return
  rm -rf $D/v2_tmp/$out; cp -r $D/$raw $D/v2_tmp/$out
  [ -n "$drop" ] && $R2D scripts/delete_wrong_episodes.py --dataset /ds/v2_tmp/$out --episode-indices $drop 2>&1 | tail -1
  local task="$RIGHT"; [ "$hand" = "left" ] && task="$LEFT"
  $R2D scripts/unify_dataset_tasks.py --input /ds/v2_tmp/$out --output /ds/v2_parts/$out --task "$task" 2>&1 | tail -1
}
part adam_v2a_raw right a_right
part adam_v2a_raw left  a_left
part adam_v2b_raw right b_right
part adam_v2b_raw left  b_left
ls $D/v2_parts
$R2D scripts/merge_datasets.py --root /ds/v2_parts --output /ds/adam_v2 2>&1 | tail -4
python3 - <<PY
import json,collections
d=json.load(open("$D/adam_v2/meta/info.json")); print("MERGED episodes",d["total_episodes"],"frames",d["total_frames"],"tasks",d["total_tasks"])
c=collections.Counter(); f=collections.Counter()
for l in open("$D/adam_v2/meta/episodes.jsonl"):
    e=json.loads(l); c[e["tasks"][0]]+=1; f[e["tasks"][0]]+=e["length"]
for k in c: print(" ",c[k],"episodes",round(f[k]/45),"s |",k)
PY
du -sh $D/adam_v2; rm -rf $D/v2_tmp
echo "$(date +%T) MERGE_DONE"
/root/adam-data/tools/up_missing.sh adam_v2 3
echo "$(date +%T) V2_READY"
