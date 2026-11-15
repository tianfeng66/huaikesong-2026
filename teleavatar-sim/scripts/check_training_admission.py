# /// script
# requires-python = ">=3.11"
# dependencies = ["pydantic>=2,<3"]
# ///
# Run: uv run scripts/check_training_admission.py SCENE AUDIT
"""Fail closed when the physics audit is failed, stale or not qualified."""
import hashlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class Audit(BaseModel):
    """Parse the subset of audit fields that controls admission."""

    model_config = ConfigDict(frozen=True, strict=True)
    model_sha256: str
    physics_smoke_passed: bool
    training_qualified: bool
    asset_sha256: dict[str, str] = {}


def main(scene: Path, report: Path) -> int:
    """Return 2 unless the matching model explicitly passed qualification."""
    audit = Audit.model_validate_json(report.read_text(encoding="utf-8"))
    matching = hashlib.sha256(scene.read_bytes()).hexdigest() == audit.model_sha256
    root = ET.parse(scene).getroot()
    # Only self-contained XML with explicit asset paths is admitted by this checker.
    assets_matching = not root.findall(".//include")
    compiler = root.find("compiler")
    if compiler is not None and any(compiler.get(k) for k in ("meshdir", "texturedir", "assetdir")):
        assets_matching = False
    for node in root.findall(".//*[@file]"):
        path = (scene.resolve().parent / node.attrib["file"]).resolve()
        expected = audit.asset_sha256.get(str(path))
        if not path.is_file() or expected is None:
            assets_matching = False
            continue
        assets_matching &= hashlib.sha256(path.read_bytes()).hexdigest() == expected
    if not (matching and assets_matching and audit.physics_smoke_passed and audit.training_qualified):
        print("BLOCKED: model hash, physics and training qualification must all pass.")
        return 2
    print("Admission flags passed; hardware calibration is a separate qualification.")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
