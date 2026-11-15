#!/usr/bin/env bash
# Pull a checkpoint (params+assets, no train_state) from A100 to B70. Re-runnable: skips files with matching size.
RUN=${1:-v1b_1114_grasp453}; STEP=${2:-14508}
SRC=/outputs/checkpoints/pi05_teleavatar_v2_chassis/$RUN/$STEP
DST=/root/adam-data/ckpt/$RUN/$STEP
SSH="ssh -i /root/adam-data/.k/team_key -p 20102 -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -o LogLevel=ERROR root@120.92.140.190"
mkdir -p "$DST"
for round in 1 2 3 4 5 6; do
  $SSH "cd $SRC && find . -type f -not -path \"./train_state/*\" -printf \"%s %p\n\"" > /tmp/ckpt_list.txt 2>/dev/null || { sleep 20; continue; }
  miss=0
  while read -r sz p; do
    f="$DST/$p"
    if [ -f "$f" ] && [ "$(stat -c %s "$f")" = "$sz" ]; then continue; fi
    miss=$((miss+1)); mkdir -p "$(dirname "$f")"
    $SSH "cat \"$SRC/$p\"" < /dev/null > "$f.part" && mv "$f.part" "$f"
  done < /tmp/ckpt_list.txt
  echo "$(date +%T) round $round missing_before=$miss"
  [ "$miss" = 0 ] && { echo DONE; exit 0; }
done
echo INCOMPLETE
