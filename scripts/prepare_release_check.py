"""Create a minimal fresh-container context from reviewed release artifacts.

No source checkout or editable install is copied into the runtime image.
Requires packaging, already supplied by the development build tools.
"""

from __future__ import annotations

import argparse
import email
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

from packaging.requirements import Requirement


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("distributions", type=Path)
    parser.add_argument("context", type=Path)
    args = parser.parse_args()
    wheels = list(args.distributions.glob("idlestop-*.whl"))
    archives = list(args.distributions.glob("idlestop-*.tar.gz"))
    assert len(wheels) == len(archives) == 1, "Use a clean dist with one wheel and one sdist"
    wheel = wheels[0]
    with zipfile.ZipFile(wheel) as archive:
        metadata_path = next(name for name in archive.namelist() if name.endswith("/METADATA"))
        metadata = email.message_from_string(archive.read(metadata_path).decode("utf-8"))
        assert metadata["Name"] == "idlestop"
    root = Path(__file__).resolve().parent.parent
    assert metadata.get_payload().strip() == (root / "README.md").read_text().strip()
    requirements = []
    for value in metadata.get_all("Requires-Dist", []):
        requirement = Requirement(value)
        if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
            requirements.append(value)
    args.context.mkdir(parents=True, exist_ok=False)
    shutil.copy2(wheel, args.context / wheel.name)
    shutil.copy2(root / "README.md", args.context / "README.md")
    shutil.copy2(root / "scripts/runpod-start.sh", args.context / "runpod-start.sh")
    shutil.copy2(root / "scripts/verify_installed_release.py", args.context)
    shutil.copy2(root / "scripts/check_vast_memory.py", args.context)
    shutil.copy2(root / "scripts/install_release_wheel.py", args.context)
    shutil.copy2(root / "scripts/benchmark.py", args.context)
    shutil.copy2(root / "scripts/verify_release_benchmark.py", args.context)
    shutil.copytree(
        root / "tests/release_fixture",
        args.context / "fixtures",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (args.context / "requirements.txt").write_text("\n".join(requirements) + "\n")
    manifest = {
        "version": metadata["Version"],
        "wheel": wheel.name,
        "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "sdist_sha256": hashlib.sha256(archives[0].read_bytes()).hexdigest(),
        "source_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip(),
    }
    (args.context / "release-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
