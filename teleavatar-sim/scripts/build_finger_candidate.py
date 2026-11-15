# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1", "pydantic>=2,<3"]
# ///
# Run: uv run scripts/build_finger_candidate.py PROJECT
"""Build a second-stage collision candidate; no collision pairs are disabled."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
from pydantic import BaseModel, ConfigDict, TypeAdapter


class Parts(BaseModel):
    """A generated body's compound geometry mapping."""

    model_config = ConfigDict(frozen=True)
    body: str
    parts: tuple[str, ...]


def main(project: Path, revision: str = "01") -> None:
    """Replace linkage envelopes only after generation completed."""
    if revision not in ("01", "02"):
        raise ValueError(revision)
    folder = project / f"assets/derived/finger-candidate-{revision}"
    manifest = TypeAdapter(list[Parts]).validate_json((folder / "manifest.json").read_text())
    root = ET.parse(project / "outputs/scene-compound-candidate.xml").getroot()
    assets = root.find("asset")
    assert assets is not None
    for entry in manifest:
        body = root.find(f".//body[@name='{entry.body}']")
        assert body is not None
        original = body.find("geom[@group='3']")
        assert original is not None
        for index, filename in enumerate(entry.parts):
            path = (folder / filename).resolve()
            if not path.is_relative_to(folder.resolve()):
                raise PermissionError(path)
            name = f"finger_{entry.body}_{index}"
            ET.SubElement(assets, "mesh", name=name, file=str(path))
            attributes = dict(original.attrib)
            attributes["mesh"] = name
            ET.SubElement(body, "geom", attributes)
        body.remove(original)
    target = project / f"outputs/scene-finger-candidate-{revision}.xml"
    ET.indent(root)
    with target.open("x", encoding="utf-8") as handle:
        handle.write(ET.tostring(root, encoding="unicode"))
    model = mujoco.MjModel.from_xml_path(str(target))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    print(f"Candidate: {model.ngeom} geoms; {data.ncon} contacts")
    print(f"Minimum distance: {min((c.dist for c in data.contact), default=0)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), sys.argv[2] if len(sys.argv) > 2 else "01")
