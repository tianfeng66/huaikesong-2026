#!/usr/bin/env bash
# Adam2.0 one-word launcher for the official B70 client. A person with the e-stop must stand by the robot.
#   adam start | status | stop
#   adam check          official pre-flight checks (joint data flowing, one publisher, chassis subscriber) - moves nothing
#   adam watch [sec]    only look: table distance + sandbag position (publishes nothing)
#   adam replay         replay training episode 154 at half speed (no model) - proves B70 can move the arms
#   adam link | linkwait [sec]   are all links up (robot, model server, client, robot data)? linkwait waits until they are
#   adam savedown             remember the arms' current pose as "fully down"; adam pose down eases the arms back to it (10 s)
#   adam pose [right|left|zero|down]   zero = official zero.py pose; otherwise arms ease (10 s) to the start pose of today's data for that hand (no argument: v1 pose)
#   adam nav where|reset P|plan P|go P   chassis: believed position / set position / show route / DRIVE to waypoint
#   adam servo [act]    creep to centre the sandbag; without 'act' it only prints the velocity it would send
#   adam release [right|left]   open that gripper (UNTESTED on the robot)
#   adam holding [right|left]        is the right gripper holding something? (finger position; threshold to be tuned on the robot)
#   adam halt           ask running robot programs to stop cleanly (Ctrl+C equivalent)
#   adam run [sec] [right|left]   the model drives the arms for N seconds; right/left picks the v2 prompt (no hand: v1 prompt)
set -euo pipefail
D=/root/adam-data/deploy
C=/root/adam-data/deploy/clientkit/run_client.sh
export OPENPI_DIR=/root/adam-data/client OUTPUTS=$D/outputs NAME=adam-client ZENOH_ENDPOINT=tcp/192.168.31.27:9000
PROMPT="Pick up the red sandbag."   # v1 model; v2 models use the hand-specific prompts below
hand_prompt() { case "$1" in left) echo "Pick up the red sandbag with the left hand." ;; right) echo "Pick up the red sandbag with the right hand." ;; *) echo "$PROMPT" ;; esac; }
start_file() { case "$1" in left) echo /outputs/ds/v2_start_left.npz ;; right) echo /outputs/ds/v2_start_right.npz ;; *) echo /outputs/ds/ep154.npz ;; esac; }
# hand "auto": look where the sandbag is (head camera) and choose; the choice is kept 3 minutes so pose and run agree.
resolve_hand() { [ "$1" = auto ] || { echo "$1"; return; }
  f=$D/outputs/hand.txt; [ -n "$(find $f -mmin -3 2>/dev/null)" ] && { cat $f; return; }
  h=$(bash $C exec python /outputs/ws/pick_hand.py 2>/dev/null | awk '/^HAND /{print $2}'); h=${h:-right}; echo $h > $f; echo $h; }
case "${1:-}" in
  hand)   rm -f $D/outputs/hand.txt; bash $C exec python /outputs/ws/pick_hand.py ;;
  link)   # is every link up? robot reachable, model server, client container, joint data flowing (odometry file fresh)
          ok=0; chk() { if eval "$2" >/dev/null 2>&1; then echo "OK    $1"; else echo "DOWN  $1"; ok=1; fi; }
          chk "robot reachable (192.168.31.27)" "ping -c1 -W1 192.168.31.27"
          chk "model server (port 8000)" "ss -ltn | grep -q ':8000 '"
          chk "client container" "docker ps --format '{{.Names}}' | grep -q '^adam-client$'"
          chk "robot data flowing (wheel encoders < 2 s old)" "python3 -c \"import json,time,sys; d=json.load(open('$D/outputs/nav_pose.json')); sys.exit(0 if time.time()-d['epoch']<2 and (d.get('enc_age') if d.get('enc_age') is not None else 9)<2 else 1)\""
          [ $ok = 0 ] && echo "LINK OK" || echo "LINK DOWN"; exit $ok ;;
  linkwait) T=${2:-90}; for i in $(seq 1 $((T/3))); do "$0" link >/dev/null 2>&1 && { echo "LINK OK"; exit 0; }; sleep 3; done; "$0" link; exit 1 ;;
  start)  touch $D/outputs/want_client; ss -ltn | grep -q ":8000 " || { echo "model server is NOT listening on 8000 - tell Claude"; exit 1; }
          bash $C start; sleep 5; docker exec -d $NAME /usr/local/bin/openpi-client-entrypoint.sh python /outputs/nav/odom_daemon.py; bash $C status ;;
  status) bash $C status; ss -ltn | grep -q ":8000 " && echo "model server: OK (port 8000)" || echo "model server: DOWN" ;;
  check)  echo "== joint state rate (expect ~100 Hz)"; bash $C exec timeout -s KILL 6 ros2 topic hz /left_arm/joint_states 2>&1 | grep -m2 "average rate"; true
          for a in left_arm right_arm; do echo "== /$a/joint_states publishers (expect 1)"; bash $C exec ros2 topic info /$a/joint_states 2>&1 | grep -i "publisher count"; done
          echo "== /api/chassis/velocity subscribers (expect zenoh_bridge_ros2dds, RELIABLE)"; bash $C exec ros2 topic info -v /api/chassis/velocity 2>&1 | grep -E "Node name|Reliability|Subscription count" ;;
  stop)   rm -f $D/outputs/want_client; bash $C stop ;;
  servo)  bash $C exec python /outputs/ws/enter_workspace.py --mode approach ${2:+--act} ;;
  teach)  bash $C exec python /outputs/ws/enter_workspace.py --mode teach --seconds "${2:-900}" ;;   # VR joystick + X records what the camera reads; never moves
  release) bash $C exec python /outputs/ws/release.py "${2:-right}" ;;
  holding) H=${2:-right}; [ "$H" = left ] || H=right; v=$(bash $C exec timeout -s KILL 8 ros2 topic echo --once /${H}_gripper/joint_states 2>/dev/null | awk "/position/{f=1;next} f&&/^- /{print \$2; exit}")
          [ -z "$v" ] && { echo "no gripper data"; exit 2; }
          echo "$H gripper position: $v"; awk -v v="$v" "BEGIN{exit !(v>0.08 && v<0.80)}" && echo "HOLDING" || { awk -v v="$v" "BEGIN{exit !(v>=0.80)}" && echo "NOT HOLDING (gripper is open)" || echo "NOT HOLDING (closed on nothing)"; exit 1; } ;;
  halt)   bash $C exec pkill -INT -f "examples/teleavatar_v2/main.py|examples/teleavatar_v2/zero.py|ep_tool.py|safe_pose.py|enter_workspace.py|nav/goto.py" || true ;;
  nav)    case "${2:-}" in
            odom)  docker exec -d $NAME /usr/local/bin/openpi-client-entrypoint.sh python /outputs/nav/odom_daemon.py; echo "odometry daemon started" ;;
            near)  bash $C exec python /outputs/nav/goto.py --near "${3:?waypoint}" ;;
            where) bash $C exec python /outputs/nav/goto.py --where ;;
            reset) bash $C exec python /outputs/nav/goto.py --reset "${3:?waypoint}" ;;
            plan)  bash $C exec python /outputs/nav/goto.py --to "${3:?waypoint}" ;;
            go)    bash $C exec python /outputs/nav/goto.py --to "${3:?waypoint}" --act ;;
            speed) echo "${3:-1}" > $D/outputs/nav/speed.txt; echo "chassis speed x$(cat $D/outputs/nav/speed.txt) (normal top speed 8 cm/s)" ;;
            jog)   bash $C exec python /outputs/nav/goto.py --jog "${3:?right_cm,forward_cm}" --act ;;   # small relative move, e.g. adam nav jog 0,5
            *) echo "adam nav where | reset <P> | plan <P> | go <P>   (P0 P1 P2 P3 P4 P5)" ;;
          esac ;;
  watch)  bash $C exec python /outputs/ws/enter_workspace.py --mode watch --seconds "${2:-30}" ;;
  replay) bash $C exec python /outputs/ws/ep_tool.py replay /outputs/ds/ep154.npz --speed 0.5 --ramp-s 10 ${ADAM_YES:+--yes} ;;
  savedown) bash $C exec python /outputs/ws/save_pose.py /outputs/ds/down.npz ;;   # remember the arms' pose right now as "fully down"
  pose)   [ "${2:-}" = down ] && { [ -f $D/outputs/ds/down.npz ] || { echo "NO DOWN POSE YET: put the arms fully down once (VR or by hand), then press 记住放下位"; exit 2; }
            bash $C exec python /outputs/ws/safe_pose.py /outputs/ds/down.npz --ramp-s 10 ${ADAM_YES:+--yes}; exit; }
          set -- "$1" "$(resolve_hand "${2:-v1}")"; echo "hand: $2"
          [ "${2:-}" = zero ] && { bash $C exec timeout -s INT 45 python examples/teleavatar_v2/zero.py || echo "ZERO POSE NOT REACHED in 45 s: arms did not follow. Is the robot in API mode (System Config -> Run mode = API)?"; exit; }   # official zero.py pose
          bash $C exec python /outputs/ws/safe_pose.py "$(start_file "${2:-v1}")" --ramp-s 10 ${ADAM_YES:+--yes} ;;
  run)    set -- "$1" "${2:-15}" "$(resolve_hand "${3:-v1}")"; echo "hand: $3"
          S=$2; case "${3:-v1}" in left) echo right ;; *) echo left ;; esac > $D/outputs/hold_arm.txt   # the arm that does not grasp keeps its pose
          docker exec -d $NAME /usr/local/bin/openpi-client-entrypoint.sh python /outputs/ws/guard.py $((S+25))
          bash $C exec python examples/teleavatar_v2/main.py --remote-host 127.0.0.1 --remote-port 8000 \
            --rtc --enable-chassis --chassis-max-vx 0.01 --chassis-max-vy 0.01 --chassis-max-wz 0.01 \
            --video-decode va --prompt "$(hand_prompt "${3:-v1}")" --num-episodes 1 --max-episode-steps $((S*45)) 2>&1 | tee -a $D/outputs/run_$(date +%H%M%S).log
          docker exec $NAME pkill -f ws/guard.py >/dev/null 2>&1; tail -n 3 $D/outputs/guard.log 2>/dev/null ;;
  *) sed -n 2,14p "$0" ;;
esac
