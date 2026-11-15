#!/usr/bin/env bash
# adam_watch.sh : keeps the B70 side alive (systemd unit adam-watch). Every 10 s it scans and brings back what is down:
#   model server (port 8000)  -> restart on the model named in infer/current_model.txt
#   client container           -> start again, only if it was started with "adam start" (flag outputs/want_client)
#   odometry daemon            -> start again inside the container (it resumes from the last saved position)
# The zenoh bridge inside the container already reconnects to the robot by itself. Nothing here moves the robot.
A=/root/adam-data; D=$A/deploy; L=$D/outputs/watch.log
log() { echo "$(date '+%F %T') $*" >> $L; }
log "watch started"
while true; do
  sleep 10
  if ! ss -ltn | grep -q ":8000 " && ! pgrep -f "switch_model.sh|deploy_model.sh" >/dev/null && ! docker ps --format '{{.Names}}' | grep -q '^adam-serve$'; then
    m=$(cat $A/infer/current_model.txt 2>/dev/null); [ -n "$m" ] && { log "model server down -> restart $m"; $A/tools/switch_model.sh "$m" >> $L 2>&1; }
  fi
  [ -f $D/outputs/want_client ] || continue
  if ! docker ps --format '{{.Names}}' | grep -q '^adam-client$'; then
    ss -ltn | grep -q ":8000 " && { log "client container down -> adam start"; /usr/local/bin/adam start >> $L 2>&1; }
    continue
  fi
  # robot data stale for > 30 s while the robot answers ping: the bridge session is dead (robot was restarted) -> restart the client
  age=$(python3 -c "import json,time;d=json.load(open('$D/outputs/nav_pose.json'));print(int(max(d.get('enc_age') or 0, time.time()-d.get('epoch',0))))" 2>/dev/null || echo 0)
  if [ "${age:-0}" -gt 30 ] && [ $(( $(date +%s) - ${last_fix:-0} )) -gt 90 ] && ping -c1 -W1 192.168.31.27 >/dev/null 2>&1; then
    last_fix=$(date +%s); log "robot data stale ${age}s -> restart client"; /usr/local/bin/adam stop >> $L 2>&1; touch $D/outputs/want_client; /usr/local/bin/adam start >> $L 2>&1; continue
  fi
  docker exec adam-client pgrep -f nav/odom_daemon.py >/dev/null 2>&1 || { log "odometry daemon down -> start"; docker exec -d adam-client /usr/local/bin/openpi-client-entrypoint.sh python /outputs/nav/odom_daemon.py; }
done
