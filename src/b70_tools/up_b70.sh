#!/usr/bin/env bash
# up_b70.sh <dataset> : run ON B70. Upload dataset to A100 in parts with retries; skips parts already complete.
N=$1; SRC=/root/adam-data/datasets/$N; DST=/data/lerobot/$N
SSH="ssh -i /root/adam-data/.k/team_key -p 20102 -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null -o ServerAliveInterval=15 -o ServerAliveCountMax=4 root@120.92.140.190"
cd $SRC
parts="meta data $(cd $SRC && ls -d videos/chunk-*/* )"
for p in $parts; do
  want=$(find $p -type f | wc -l)
  for try in 1 2 3 4 5 6; do
    have=$($SSH "find $DST/$p -type f 2>/dev/null | wc -l" 2>/dev/null)
    if [ "$have" = "$want" ]; then echo "$(date +%T) ok $p $want files"; break; fi
    echo "$(date +%T) send $p (have ${have:-0}/$want) try $try"
    tar cf - $p | $SSH "mkdir -p $DST && rm -rf $DST/$p && tar xf - -C $DST" 2>/dev/null
  done
done
tot=$(find . -type f | wc -l); rt=$($SSH "find $DST -type f | wc -l" 2>/dev/null)
echo "$(date +%T) local $tot remote $rt"; [ "$tot" = "$rt" ] && echo UPLOAD_OK
