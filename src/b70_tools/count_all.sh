#!/usr/bin/env bash
# count_all.sh : count X/Y takes for every complete bag under /root/adam-data/bags (B70 only, no robot access)
docker run --rm --entrypoint bash -v /root/adam-data:/w openpi-xpu-env:v0.1.0 -c '
cd /w/bags
for d in rec_*/; do id=${d%/}; [ -f $id/metadata.yaml ] || continue
  PYTHONPATH=/w/pylib python /w/tools/xy_count.py /w/bags/$id > /w/bags/$id.xy.json 2>/dev/null
  python - "$id" <<PY
import json,sys
i=sys.argv[1]; d=json.load(open("/w/bags/%s.xy.json"%i)); e=d["episodes"]
k=sorted(x["dur"] for x in e if x["status"].startswith("keep"))
print(i[4:19], "bag", d["bag_seconds"], "s | X", d["x_presses"], "Y", d["y_presses"], "| keep", len(k), "takes,", d["keep_seconds"], "s | durs", k)
PY
done'
