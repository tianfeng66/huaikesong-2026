"""fix_idle.py <dataset_dir> : the arm that does not grasp gets action = measured position (its recorded teleop command is junk).
Hand comes from the episode task text. Rewrites the 'action' column in place and the action stats in meta/episodes_stats.jsonl."""
import sys, json, glob, os, numpy as np, pyarrow as pa, pyarrow.parquet as pq
D = sys.argv[1]
hand = {}
for l in open(f"{D}/meta/episodes.jsonl"):
    e = json.loads(l); hand[e["episode_index"]] = "left" if "left" in e["tasks"][0] else "right"
stats = {}; before = {"left": [], "right": []}
for f in sorted(glob.glob(f"{D}/data/chunk-*/episode_*.parquet")):
    ep = int(os.path.basename(f)[8:14]); t = pq.read_table(f)
    a = np.stack(t.column("action").to_numpy(zero_copy_only=False)).astype(np.float32)
    s = np.stack(t.column("observation.state").to_numpy(zero_copy_only=False)).astype(np.float32)
    sl = slice(8, 15) if hand[ep] == "left" else slice(0, 7)          # idle arm joints
    before[hand[ep]].append(float(np.abs(a[:, sl] - s[:, sl]).max()))
    a[:, sl] = s[:, sl]
    i = t.schema.get_field_index("action"); typ = t.schema.field(i).type
    flat = pa.array(a.reshape(-1), type=typ.value_type)
    col = pa.FixedSizeListArray.from_arrays(flat, a.shape[1]) if pa.types.is_fixed_size_list(typ) else pa.ListArray.from_arrays(pa.array(np.arange(0, a.size + 1, a.shape[1]), type=pa.int32()), flat)
    t2 = t.set_column(i, t.schema.field(i), col.cast(typ)).replace_schema_metadata(t.schema.metadata)
    pq.write_table(t2, f + ".tmp"); os.replace(f + ".tmp", f)
    stats[ep] = {"min": a.min(0).tolist(), "max": a.max(0).tolist(), "mean": a.mean(0).tolist(), "std": a.std(0).tolist(), "count": [len(a)]}
p = f"{D}/meta/episodes_stats.jsonl"
if os.path.exists(p):
    out = []
    for l in open(p):
        r = json.loads(l)
        if "action" in r.get("stats", {}): r["stats"]["action"] = stats[r["episode_index"]]
        out.append(json.dumps(r))
    open(p, "w").write("\n".join(out) + "\n")
for h in before: print(f"{h}-hand episodes {len(before[h])}: idle-arm |cmd-pos| max, median over episodes {np.median(before[h]):.2f} rad -> 0")
print("FIX_IDLE_DONE", len(stats))
