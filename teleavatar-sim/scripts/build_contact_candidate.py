# /// script
# requires-python = ">=3.11"
# dependencies = ["mujoco==4.0.1"]
# ///
# Run: uv run scripts/build_contact_candidate.py PROJECT
"""Create an unqualified compound-collision scene without changing the baseline."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco


def main(project: Path) -> None:
    """Replace four convex envelopes with completed compound decompositions."""
    folder = project / "assets/derived/contact-candidate-01"
    if not (folder / "manifest.json").is_file():
        raise FileNotFoundError(folder / "manifest.json")
    root = ET.parse(project / "outputs/scene-v2.xml").getroot()
    assets = root.find("asset")
    assert assets is not None
    replacements = (("lg_base_link", "lg-base_link"), ("rg_base_link", "rg-base_link"),
                    ("armL5_link", "armL5_link"), ("armR5_link", "armR5_link"))
    for body_name, stem in replacements:
        body = root.find(f".//body[@name='{body_name}']")
        assert body is not None
        original = body.find("geom[@group='3']")
        assert original is not None
        parts = sorted(folder.glob(f"{stem}-*.obj"))
        if not parts:
            raise FileNotFoundError(folder / f"{stem}-*.obj")
        for index, path in enumerate(parts):
            name = f"compound_{body_name}_{index}"
            ET.SubElement(assets, "mesh", name=name, file=str(path))
            attributes = dict(original.attrib)
            attributes["mesh"] = name
            ET.SubElement(body, "geom", attributes)
        body.remove(original)
    output = project / "outputs/scene-compound-candidate.xml"
    ET.indent(root)
    with output.open("x", encoding="utf-8") as handle:
        handle.write(ET.tostring(root, encoding="unicode"))
    model = mujoco.MjModel.from_xml_path(str(output))
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    print(f"Candidate only: {model.ngeom} geometries, {data.ncon} contacts")
    print(f"Minimum contact distance: {min((c.dist for c in data.contact), default=0)}")
    print("No baseline overwrite. Run validate_physics before use.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
