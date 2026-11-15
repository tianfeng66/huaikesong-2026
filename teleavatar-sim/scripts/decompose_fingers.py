# /// script
# requires-python = ">=3.11"
# dependencies = ["trimesh", "scipy", "coacd", "numpy"]
# ///
# Run: uv run scripts/decompose_fingers.py PROJECT
"""Prepare independent finger collision candidates without suppressing contacts."""
import json
import sys
from pathlib import Path

import coacd
import trimesh


def main(project: Path) -> None:
    """Decompose small linkage meshes; preserve all source files."""
    source = project / "assets/vendor/textured/collision"
    output = project / "assets/derived/finger-candidate-02"
    output.mkdir(parents=True, exist_ok=False)
    records = []
    for side in ("lg", "rg"):
        for index in (1, 2, 3, 4, 5, 6, 7, 9, 10):
            stem = f"{side}-link{index}"
            mesh = trimesh.load_mesh(source / f"{stem}.STL")
            parts = coacd.run_coacd(coacd.Mesh(mesh.vertices, mesh.faces),
                                   threshold=0.02, max_convex_hull=-1, merge=False,
                                   resolution=1500, mcts_iterations=30, seed=0)
            names = []
            for part, (vertices, faces) in enumerate(parts):
                path = output / f"{stem}-{part:03d}.obj"
                trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(path)
                names.append(path.name)
            records.append({"body": f"{side}_link{index}", "parts": names})
            print(f"{stem}: {len(parts)} hulls", flush=True)
    (output / "manifest.json").write_text(json.dumps(records, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
