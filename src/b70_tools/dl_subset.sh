#!/usr/bin/env bash
# dl_subset.sh <subset> : download one subset of the Lingyu open dataset via hf-mirror with 16 parallel curls; resumable.
SUB=$1; REPO=LingYu-Robotics/lingyu-realworld-robotics-dataset; M=https://hf-mirror.com
OUT=/data/ext_lingyu; mkdir -p $OUT; cd $OUT
python3 - "$SUB" > /tmp/dl_$SUB.txt <<'PY'
import json,sys,urllib.request
sub=sys.argv[1]; base="https://hf-mirror.com/api/datasets/LingYu-Robotics/lingyu-realworld-robotics-dataset/tree/main/"
def walk(p):
    url=base+p+"?limit=1000"; 
    while url:
        r=urllib.request.urlopen(url,timeout=60); d=json.load(r)
        for x in d:
            if x["type"]=="directory": yield from walk(x["path"])
            else: yield x["path"], x.get("size",0)
        link=r.headers.get("Link") or ""; url=None
        if 'rel="next"' in link: url=link.split(";")[0].strip("<> ")
for p,s in walk(sub): print(p, s)
PY
echo "$(date +%T) files $(wc -l < /tmp/dl_$SUB.txt) total_GB $(awk '{s+=$2} END{printf "%.1f", s/1e9}' /tmp/dl_$SUB.txt)"
cut -d' ' -f1 /tmp/dl_$SUB.txt | xargs -P 16 -I{} sh -c 'mkdir -p "$(dirname "{}")"; curl -sL -C - --retry 8 --retry-delay 5 -m 7200 -o "{}" "'$M'/datasets/'$REPO'/resolve/main/{}"'
echo "$(date +%T) DL_DONE $(du -sm $SUB | cut -f1) MB"
