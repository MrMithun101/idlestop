"""Package reviewed wheel/source plus accessible offline docs; no upload/install.

Runtime requirements stay on PyPI; idlestop is installed from the same verified file.
https://packaging.python.org/en/latest/guides/using-testpypi/
"""

from __future__ import annotations

import argparse
import email
import hashlib
import io
import json
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path

from packaging.requirements import Requirement

VERIFY = '''"""Check this unpacked bundle before installing; no network or package imports."""
import email
import hashlib
import json
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
manifest = json.loads((root / "manifest.json").read_text())
version = manifest["version"]
required = {"idlestop-" + version + "-py3-none-any.whl", "idlestop-" + version + ".tar.gz",
            "README.html", "guide.md", "docs-sources.json", "requirements.txt",
            "INSTALL.md", "verify_bundle.py"}
if set(manifest["files"]) != required:
    raise SystemExit("Incomplete or unexpected bundle manifest")
for name, expected in manifest["files"].items():
    if name != Path(name).name or name.startswith("."):
        raise SystemExit("Unsafe bundle filename")
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
        raise SystemExit("Bundle checksum mismatch; do not install")
wheel = root / ("idlestop-" + manifest["version"] + "-py3-none-any.whl")
with zipfile.ZipFile(wheel) as archive:
    entries = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
    if len(entries) != 1:
        raise SystemExit("Invalid wheel metadata")
    metadata = email.message_from_bytes(archive.read(entries[0]))
if metadata["Name"] != "idlestop" or metadata["Version"] != manifest["version"]:
    raise SystemExit("Bundle version mismatch; do not install")
print("Verified idlestop " + manifest["version"] + "; source " + manifest["source_commit"])
print("Live RunPod acceptance and independent-user feedback remain pending.")
'''


def create_bundle(distributions: Path, output: Path, source_commit: str) -> dict[str, object]:
    if re.fullmatch(r"[a-f0-9]{40}", source_commit) is None:
        raise ValueError("Use the full reviewed source revision")
    wheels = list(distributions.glob("idlestop-*.whl"))
    sources = list(distributions.glob("idlestop-*.tar.gz"))
    if len(wheels) != 1 or len(sources) != 1:
        raise ValueError("Use a clean dist with one reviewed wheel and source archive")
    wheel, source = wheels[0], sources[0]
    with zipfile.ZipFile(wheel) as archive:
        paths = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        if len(paths) != 1:
            raise ValueError("Invalid wheel metadata")
        metadata = email.message_from_bytes(archive.read(paths[0]))
        version = metadata["Version"]
        if (
            metadata["Name"] != "idlestop"
            or not version
            or wheel.name != f"idlestop-{version}-py3-none-any.whl"
            or source.name != f"idlestop-{version}.tar.gz"
        ):
            raise ValueError("Distribution identity/version mismatch")
        html = archive.read("idlestop/data/beta/index.html")
        guide = archive.read("idlestop/data/beta/guide.md")
        docs_manifest = archive.read("idlestop/data/beta/sources.json")
        if json.loads(docs_manifest)["version"] != version:
            raise ValueError("Documentation version mismatch")
    with tarfile.open(source) as archive:
        paths = [m for m in archive.getmembers() if m.name.endswith("/PKG-INFO")]
        if len(paths) != 1:
            raise ValueError("Invalid source metadata")
        stream = archive.extractfile(paths[0])
        if stream is None:
            raise ValueError("Missing source metadata")
        info = email.message_from_bytes(stream.read())
        if info["Name"] != "idlestop" or info["Version"] != version:
            raise ValueError("Source version mismatch")
    requirements = []
    for value in metadata.get_all("Requires-Dist", []):
        requirement = Requirement(value)
        if requirement.url:
            raise ValueError("Runtime dependencies must resolve from the declared index")
        if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
            requirements.append(value)
    instructions = f"""# idlestop {version} — supervised dry-run beta

First compare the ZIP SHA-256 with the value supplied separately by your supervisor.
Unpack into a fresh directory, open README.html in your browser, and verify locally:

    python verify_bundle.py
    python3 -m venv .venv-beta
    . .venv-beta/bin/activate
    python -m pip install --index-url https://pypi.org/simple/ -r requirements.txt
    python -m pip install --no-index --no-deps ./{wheel.name}
    idlestop --version

Use a clean pip configuration without additional indexes. The local wheel above is
exactly the file checked by the verifier; it is not downloaded a second time.
See README.html for monitor-only setup, the separate disposable RunPod trial,
feedback and recovery. Independent testers must stay in dry run.
No GPU/provider/phone/persistence acceptance is claimed by this bundle.
GitHub stays private; contact your supervisor through the invitation channel.
Checksums detect changes, not an attacker who can rewrite the manifest/verifier.
"""
    files = {
        wheel.name: wheel.read_bytes(),
        source.name: source.read_bytes(),
        "README.html": html,
        "guide.md": guide.replace(b"index.html#", b"README.html#"),
        "docs-sources.json": docs_manifest,
        "requirements.txt": ("\n".join(requirements) + "\n").encode(),
        "INSTALL.md": instructions.encode(),
        "verify_bundle.py": VERIFY.encode(),
    }
    manifest = {
        "version": version,
        "source_commit": source_commit,
        "live_runpod_acceptance": "pending",
        "independent_user_feedback": "pending",
        "files": {n: hashlib.sha256(data).hexdigest() for n, data in sorted(files.items())},
    }
    files["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    # Fixed timestamps/permissions: no local usernames, paths or file mtimes leak.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            item = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            item.external_attr = 0o100600 << 16
            archive.writestr(item, data)
    with output.open("xb") as stream:
        stream.write(buffer.getvalue())
    return {
        "version": version,
        "source_commit": source_commit,
        "zip_sha256": hashlib.sha256(buffer.getvalue()).hexdigest(),
        "files": manifest["files"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("distributions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    status = subprocess.check_output(
        ["git", "-c", "core.fsmonitor=false", "status", "--porcelain"], cwd=root, text=True
    )
    if status.strip():
        raise SystemExit(
            "Commit/review a clean checkout before binding a beta bundle to its source"
        )
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    print(json.dumps(create_bundle(args.distributions, args.output, source), indent=2))


if __name__ == "__main__":
    main()
