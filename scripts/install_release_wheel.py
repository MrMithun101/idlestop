"""Install exactly the reviewed local or TestPyPI wheel inside a fresh build image.

Dependencies are installed separately from PyPI by Release.Dockerfile. Index
access here requests only idlestop, then installs the hash-verified local file.
https://packaging.python.org/en/latest/guides/using-testpypi/ (checked 2026-12-07)
"""

from __future__ import annotations

import argparse
import email
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def install(root: Path, source: str) -> dict[str, str]:
    manifest = json.loads((root / "release-manifest.json").read_text())
    version = manifest["version"]
    name = manifest["wheel"]
    digest = manifest["wheel_sha256"]
    if (
        source not in ("local", "testpypi")
        or not isinstance(version, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.!+_-]{0,127}", version)
        or not isinstance(name, str)
        or Path(name).name != name
        or not name.endswith(".whl")
        or not isinstance(digest, str)
        or not re.fullmatch(r"[0-9a-f]{64}", digest)
    ):
        raise ValueError("Invalid release manifest or source")
    # Ignore ambient pip configuration/index overrides in this isolated build tool.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("PIP_")}
    environment["PIP_CONFIG_FILE"] = os.devnull
    pip = [sys.executable, "-m", "pip", "--disable-pip-version-check"]
    with tempfile.TemporaryDirectory(prefix="idlestop-release-wheel-") as temporary:
        wheel = root / name
        if source == "testpypi":
            subprocess.run(
                [
                    *pip,
                    "download",
                    "--no-cache-dir",
                    "--index-url",
                    "https://test.pypi.org/simple/",
                    "--no-deps",
                    "--only-binary=:all:",
                    "--dest",
                    temporary,
                    f"idlestop=={version}",
                ],
                check=True,
                env=environment,
                timeout=180,
            )
            wheels = list(Path(temporary).glob("*.whl"))
            if len(wheels) != 1 or wheels[0].name != name:
                raise ValueError("Index did not return the reviewed wheel filename")
            wheel = wheels[0]
        if hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
            raise ValueError("Wheel differs from reviewed artifact")
        with zipfile.ZipFile(wheel) as archive:
            metadata_files = [p for p in archive.namelist() if p.endswith(".dist-info/METADATA")]
            if len(metadata_files) != 1:
                raise ValueError("Invalid wheel metadata")
            metadata = email.message_from_bytes(archive.read(metadata_files[0]))
            if metadata["Name"] != "idlestop" or metadata["Version"] != version:
                raise ValueError("Wheel metadata differs from release manifest")
        subprocess.run(
            [*pip, "install", "--no-cache-dir", "--no-deps", "--no-index", str(wheel)],
            check=True,
            env=environment,
            timeout=120,
        )
    return {"version": version, "source": source, "wheel_sha256": digest}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("local", "testpypi"), required=True)
    args = parser.parse_args()
    print(json.dumps(install(Path(__file__).resolve().parent, args.source), indent=2))


if __name__ == "__main__":
    main()
