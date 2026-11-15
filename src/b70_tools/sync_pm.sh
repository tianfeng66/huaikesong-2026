#!/usr/bin/env bash
# sync_bags.sh : gently pull today's quality-pass recordings from robot to B70, one at a time, rate-limited.
# Skips the recording in progress. Safe to re-run. Log: /root/adam-data/sync.log
R=http://192.168.31.27:5173/api/v1
RATE=${RATE:-10M}
cd /root/adam-data/bags
ids=$(curl -s -m 8 $R/records | python3 -c "
import json,sys
for x in sorted(json.load(sys.stdin)['data']['records'],key=lambda x:x['created_at']):
    if x['created_at'].startswith('2026-11-1') and x['created_at']>='2026-11-15T13' and x['status']=='completed' and x['quality_status']=='pass': print(x['record_id'])")
for id in $ids; do
  [ -f "$id/metadata.yaml" ] && continue
  echo "$(date +%T) fetch $id"
  true
  curl -s -m 10 -X POST $R/records/$id/downloads >/dev/null
  for i in $(seq 1 100); do curl -s -m 8 $R/records/$id/downloads/latest | grep -q '"ready_to_download":true' && break; sleep 3; done
  if curl -s -C - --limit-rate $RATE -m 7200 -o $id.zip $R/records/$id/download && python3 -c "import zipfile;zipfile.ZipFile('$id.zip').extractall('.')"; then
    rm -f $id.zip; echo "$(date +%T) ok $id $(du -sh $id | cut -f1)"
  else echo "$(date +%T) FAIL $id"; rm -rf $id.zip; fi
done
echo "$(date +%T) sync done"
