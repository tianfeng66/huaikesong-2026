#!/usr/bin/env python3
"""Run the official zero_from_episode.py / replay_episode.py with an .npz episode instead of parquet
(the client image has no pyarrow). Usage: ep_tool.py zero|replay <episode.npz> [official args...]
The npz holds 'action' and 'state' arrays [T, 76] and 'fps'."""
import sys, pathlib
import numpy as np
sys.path.insert(0, "/app")
which, npz = sys.argv[1], sys.argv[2]
import examples.teleavatar_v2.replay_episode as rep

def load_episode(dataset_root, episode, source):
    d = np.load(npz); data = d["action" if source == "action" else "state"].astype(np.float32)
    return (data[:, 0:7], data[:, 8:15], rep.gripper_effort_to_trigger(data[:, 39]),
            rep.gripper_effort_to_trigger(data[:, 47]), float(d["fps"]))

rep.load_episode = load_episode
sys.argv = [which, "--dataset", str(pathlib.Path(npz).parent), "--episode", "154"] + sys.argv[3:]
if which == "zero":
    import examples.teleavatar_v2.zero_from_episode as z
    z.load_episode = load_episode; z.main()
else:
    rep.main()
