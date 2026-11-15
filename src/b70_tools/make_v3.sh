#!/usr/bin/env bash
# make_v3.sh : rebuild adam_v3 from ALL classified batches (adam_v2?_raw), hand-specific prompts, merge, upload to A100.
# Safe to re-run after every new batch: parts already built are reused, earlier episodes keep their index.
set -u
A=/root/adam-data; D=$A/datasets; IMG=rosbag2lerobot:0.2.0-20261030; PY=/opt/conda/envs/rosbag2lerobot/bin/python
R2D="docker run --rm --user 0:0 -w /workspace/rosbag_to_dataset_TA2 -v $A/r2d:/workspace/rosbag_to_dataset_TA2 -v $D:/ds --entrypoint $PY $IMG"
RIGHT="Pick up the red sandbag with the right hand."; LEFT="Pick up the red sandbag with the left hand."
mkdir -p $D/v3_parts $D/v3_tmp
for raw in $(ls -d $D/adam_v2?_raw | xargs -n1 basename | sort); do
  [ -f $D/$raw.clean.json ] || continue
  b=${raw#adam_v2}; b=${b%_raw}
  for hand in right left; do
    out=${b}_${hand}; [ -f $D/v3_parts/$out/meta/info.json ] && continue
    keep=$(python3 -c "import json;d=json.load(open('$D/$raw.clean.json'));print(sum(1 for r in d['episodes'] if r['keep'] and r['hand']=='$hand'))")
    [ "$keep" = "0" ] && continue
    drop=$(python3 -c "import json;d=json.load(open('$D/$raw.clean.json'));print(' '.join(str(r['ep']) for r in d['episodes'] if not (r['keep'] and r['hand']=='$hand')))")
    rm -rf $D/v3_tmp/$out $D/v3_parts/$out; cp -r $D/$raw $D/v3_tmp/$out
    [ -n "$drop" ] && $R2D scripts/delete_wrong_episodes.py --dataset /ds/v3_tmp/$out --episode-indices $drop 2>&1 | tail -1
    task="$RIGHT"; [ "$hand" = "left" ] && task="$LEFT"
    $R2D scripts/unify_dataset_tasks.py --input /ds/v3_tmp/$out --output /ds/v3_parts/$out --task "$task" 2>&1 | tail -1
    rm -rf $D/v3_tmp/$out; echo "part $out keep=$keep"
  done
done
ls $D/v3_parts | tr "\n" " "; echo
rm -rf $D/adam_v3
$R2D scripts/merge_datasets.py --root /ds/v3_parts --output /ds/adam_v3 2>&1 | tail -1
python3 - <<PY
import json,collections
d=json.load(open("$D/adam_v3/meta/info.json")); print("V3 episodes",d["total_episodes"],"frames",d["total_frames"],"tasks",d["total_tasks"])
c=collections.Counter(); f=collections.Counter()
for l in open("$D/adam_v3/meta/episodes.jsonl"):
    e=json.loads(l); c[e["tasks"][0]]+=1; f[e["tasks"][0]]+=e["length"]
for k in c: print(" ",c[k],"episodes",round(f[k]/45),"s |",k)
PY
docker run --rm --entrypoint python -v $A:/w openpi-xpu-env:v0.1.0 -c "
import pandas as pd, numpy as np, glob
m=0
for f in glob.glob('/w/datasets/adam_v3/data/chunk-000/*.parquet'):
    a=np.stack(pd.read_parquet(f,columns=['action'])['action'].values); m=max(m,float(np.abs(a[:,73:76]).max())); assert np.isfinite(a).all()
print('max chassis cmd',m)" 2>&1 | tail -1
du -sh $D/adam_v3; echo "$(date +%T) V3_MERGED"
docker run --rm --entrypoint python -v $A:/w openpi-xpu-env:v0.1.0 /w/tools/fix_idle.py /w/datasets/adam_v3 2>&1 | tail -3
# parquet sizes may not change, so the size-based uploader would skip them: drop data/ and meta/ on A100 first (small files)
ssh -i $A/.k/team_key -p 20102 -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null root@120.92.140.190 "rm -rf /data/lerobot/adam_v3/data /data/lerobot/adam_v3/meta" 2>/dev/null; echo "remote data/meta cleared rc=$?"
/root/adam-data/tools/up_missing.sh adam_v3 3 | tail -3
echo "$(date +%T) V3_UPLOADED"
