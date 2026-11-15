#!/usr/bin/env bash
# up_missing.sh <dataset> [streams] : run ON B70. Sends only files missing/size-mismatched on A100; loops until complete. Self-healing.
N=$1; K=${2:-3}; SRC=/root/adam-data/datasets/$N; DST=/data/lerobot/$N
SSH="ssh -i /root/adam-data/.k/team_key -p 20102 -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null -o ServerAliveInterval=10 -o ServerAliveCountMax=3 root@120.92.140.190"
cd $SRC || exit 1
for round in $(seq 1 60); do
  find . -type f -printf '%P %s\n' | sort > /tmp/up_local.txt
  if ! $SSH "mkdir -p $DST && cd $DST && find . -type f -printf '%P %s\n' | sort" > /tmp/up_remote.txt 2>/dev/null; then echo "$(date +%T) A100 unreachable, retry"; sleep 15; continue; fi
  comm -23 /tmp/up_local.txt /tmp/up_remote.txt | cut -d' ' -f1 > /tmp/up_todo.txt
  n=$(wc -l < /tmp/up_todo.txt)
  echo "$(date +%T) round $round: missing $n / $(wc -l < /tmp/up_local.txt)"
  if [ "$n" = "0" ]; then echo UPLOAD_OK; exit 0; fi
  rm -f /tmp/up_part_*; split -n r/$K /tmp/up_todo.txt /tmp/up_part_
  for f in /tmp/up_part_*; do ( tar cf - -T $f | $SSH "tar xf - -C $DST" 2>/dev/null ) & done
  wait
  sleep 3
done
echo UPLOAD_GAVE_UP
