#!/usr/bin/env bash
# fetch_count.sh <record_id>...  : pull bag from robot to B70 (if missing) and count X/Y takes
R=http://192.168.31.27:5173/api/v1/records
cd /root/adam-data/bags
for id in "$@"; do
  if [ ! -f "$id/metadata.yaml" ]; then
    curl -s -m 10 -X POST $R/$id/downloads >/dev/null
    for i in $(seq 1 60); do curl -s -m 8 $R/$id/downloads/latest | grep -q '"ready_to_download":true' && break; sleep 3; done
    curl -s -m 900 -o $id.zip $R/$id/download && python3 -c "import zipfile,sys;zipfile.ZipFile('$id.zip').extractall('.')" && rm -f $id.zip
  fi
done
docker run --rm --entrypoint bash -v /root/adam-data:/w openpi-xpu-env:v0.1.0 -c '
for id in '"$*"'; do echo "### $id"; PYTHONPATH=/w/pylib python /w/tools/xy_count.py /w/bags/$id | python -c "
import json,sys
d=json.load(sys.stdin); e=d.pop(\"episodes\"); k=[x[\"dur\"] for x in e if x[\"status\"].startswith(\"keep\")]
print(d); print(\"durs\", sorted(k))"; done' 2>&1 | grep -v "^$"
