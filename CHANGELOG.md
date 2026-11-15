# Versions

## v0.3.1 — 2026-11-15 night

- `docs/model_versions.md` — the four model versions (P0.5 base, V1, V2, V3): data, training, prompts, where the weights are.
- v3 dataset: 207 episodes, idle-arm commands fixed (`src/b70_tools/fix_idle.py`); training started 21:50. Control panel can switch to v3.
- `adam hand` / hand `auto` for `adam pose|run`: choose the grasping hand from the sandbag position in the head camera (`src/workspace/pick_hand.py`, split u = 0.51 from 154 episodes: right 98.8 %, left 100 % on frame 0). Not yet tested on the robot; not used by the full mission (the sandbag is not visible from P0).

## v0.3.0 — 2026-11-15 evening (handover for agent adaptation)

Models: v1 (`adam_v1b_14508`, right hand, default on B70), v2 (`adam_v2_5999`, hand-specific prompts). v3 data: 154 episodes (right 80, left 74), training pending.

- `src/deploy/adam.sh` — one entry for everything on B70 (`adam start|check|pose|run|nav|holding|release|halt`). `adam pose zero` = official `zero.py` pose.
- `src/workspace/` — sandbag locator (head stereo), workspace entry, start pose (`safe_pose.py`, now from measured state), guards.
- `src/nav/` — waypoints, wheel odometry daemon, `goto.py`, offline cruise simulation.
- `src/orchestrator/mission.py` — 18-step mission (P0→P5, grasp, hold, place).
- `src/ui/` — control panel (port 18790 on B70).
- `src/b70_tools/` — data pipeline on B70: pull, convert, classify (4-step / two-hand filter), build v2/v3, upload to A100, pull and convert checkpoints, switch model.
- `src/client_patch/hold_idle_arm.patch` — patch to the official client: the arm that does not grasp keeps its pose (`/outputs/hold_arm.txt` = left|right|none).

Known gaps: grasp success rate not measured; full chassis cruise not verified; `release.py` untested; idle-arm commands in v1/v2 training data are wrong (fix planned for v3).

## v0.2.0 — 2026-11-15 noon
First real-robot VLA run (v1), control panel, waypoint calibration.

## v0.1.0 — 2026-11-14
Data SOP, first dataset, v1 training.
