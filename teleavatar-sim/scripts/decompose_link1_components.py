# /// script
# requires-python = ">=3.11"
# dependencies = ["trimesh", "scipy", "networkx", "coacd", "numpy"]
# ///
# Run: uv run scripts/decompose_link1_components.py PROJECT
"""Preserve disconnected source solids during diagnostic link1 decomposition."""
import json
import sys
from pathlib import Path

import coacd
import trimesh


def main(project: Path) -> None:
    """Decompose each original solid separately without changing its coordinates."""
    output = project / "assets/derived/link1-components-01"
    output.mkdir(parents=True, exist_ok=False)
    records = []
    for side in ("lg", "rg"):
        mesh = trimesh.load_mesh(project / f"assets/vendor/textured/collision/{side}-link1.STL")
        solids = mesh.split(only_watertight=False, repair=False)
        files = []
        for index, solid in enumerate(solids):
            print(f"{side} solid {index}: {len(solid.faces)} faces", flush=True)
            parts = coacd.run_coacd(coacd.Mesh(solid.vertices, solid.faces),
                                   threshold=0.005, merge=False, max_convex_hull=-1,
                                   preprocess_resolution=80, resolution=2000,
                                   mcts_iterations=40, seed=0)
            for part, (vertices, faces) in enumerate(parts):
                target = output / f"{side}-{index}-{part}.obj"
                trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(target)
                files.append(target.name)
        records.append({"body": f"{side}_link1", "parts": files, "qualified": False})
        print(f"{side}: {len(files)} candidate hulls", flush=True)
    (output / "manifest.json").write_text(json.dumps(records, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
