"""Copy dataset data/ parquet with action[73:76] (chassis target vel) forced to exactly 0. Usage: zero_chassis.py <src_ds> <dst_data_dir>"""
import sys, glob, os, numpy as np, pyarrow as pa, pyarrow.parquet as pq
src, dst = sys.argv[1], sys.argv[2]
nz = tot = 0; mx = 0.0
for f in sorted(glob.glob(src + "/data/chunk-*/episode_*.parquet")):
    t = pq.read_table(f)
    col = t.column("action"); typ = col.type
    a = np.array(col.to_pylist(), dtype=np.float32)
    c = a[:, 73:76]; nz += int((np.abs(c) > 0).any(1).sum()); tot += len(a); mx = max(mx, float(np.abs(c).max()))
    a[:, 73:76] = 0.0
    if pa.types.is_fixed_size_list(typ):
        new = pa.FixedSizeListArray.from_arrays(pa.array(a.reshape(-1), type=typ.value_type), typ.list_size)
    else:
        new = pa.array(a.tolist(), type=typ)
    t2 = t.set_column(t.schema.get_field_index("action"), t.schema.field("action"), new)
    out = f.replace(src + "/data", dst); os.makedirs(os.path.dirname(out), exist_ok=True)
    pq.write_table(t2, out)
print("frames", tot, "with nonzero chassis", nz, "max abs", mx, "type", typ)
t = pq.read_table(out); b = np.array(t.column("action").to_pylist()); print("check last file chassis max", float(np.abs(b[:,73:76]).max()), "schema same", t.schema.equals(pq.read_table(f).schema))
