#!/usr/bin/env bash
# pull_only.sh <since ISO> : pull completed recordings (>= 60 s) made since <since> to /root/adam-data/bags. No conversion.
SINCE=$1; R=http://192.168.31.27:5173/api/v1; RATE=${RATE:-11M}; cd /root/adam-data/bags
ids=$(curl -s -m 10 $R/records | python3 -c "
import json,sys
for x in sorted(json.load(sys.stdin)[\"data\"][\"records\"],key=lambda x:x[\"created_at\"]):
    if x[\"created_at\"]>=\"$SINCE\" and x[\"status\"]==\"completed\" and x[\"duration\"]>=60: print(x[\"record_id\"])")
for id in $ids; do
  [ -f "$id/metadata.yaml" ] && { echo "$(date +%T) have $id"; continue; }
  echo "$(date +%T) fetch $id"; curl -s -m 10 -X POST $R/records/$id/downloads >/dev/null
  for i in $(seq 1 100); do curl -s -m 8 $R/records/$id/downloads/latest | grep -q "\"ready_to_download\":true" && break; sleep 3; done
  if curl -s -C - --limit-rate $RATE -m 7200 -o $id.zip $R/records/$id/download && python3 -c "import zipfile;zipfile.ZipFile(\"$id.zip\").extractall(\".\")"; then rm -f $id.zip; echo "$(date +%T) ok $id $(du -sh $id | cut -f1)"; else echo "$(date +%T) FAIL $id"; fi
done
echo "$(date +%T) PULL_DONE"
