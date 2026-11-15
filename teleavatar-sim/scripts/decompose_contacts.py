# /// script
# requires-python = ">=3.11"
# dependencies = ["trimesh", "scipy", "coacd", "numpy"]
# ///
# Run: uv run scripts/decompose_contacts.py PROJECT OUTPUT_DIRECTORY
"""Generate candidate compound collisions; never promote without contact tests."""
import json
import sys
from pathlib import Path

import coacd
import trimesh


def main(project: Path, output: Path, precise_base: bool = False) -> None:
    """Preserve source geometry and produce deterministic convex candidates."""
    output.mkdir(parents=True, exist_ok=False)
    source = project / "assets/vendor/textured/collision"
    names = ("lg-base_link", "rg-base_link") if precise_base else (
        "lg-base_link", "rg-base_link", "armL5_link", "armR5_link")
    results = []
    for name in names:
        original = trimesh.load_mesh(source / f"{name}.STL")
        mesh = coacd.Mesh(original.vertices, original.faces)
        print(f"Decomposing {name}: {len(original.faces)} source triangles", flush=True)
        parts = coacd.run_coacd(mesh, threshold=0.01 if precise_base else 0.03,
                               max_convex_hull=-1 if precise_base else 32,
                               merge=not precise_base,
                               preprocess_resolution=80 if precise_base else 40, resolution=1500,
                               mcts_iterations=40, seed=0)
        files = []
        for index, (vertices, faces) in enumerate(parts):
            target = output / f"{name}-{index:03d}.obj"
            trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(target)
            files.append(target.name)
        results.append({"source": str(source / f"{name}.STL"), "parts": files,
                        "validated": False})
        print(f"Candidate {name}: {len(parts)} hulls", flush=True)
    (output / "manifest.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), "--precise-base" in sys.argv[3:])
