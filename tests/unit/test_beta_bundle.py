"""Shareable artifacts bind exact bytes and verify without importing package code."""

import io
import json
import runpy
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

BUILD = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/prepare_beta_bundle.py"))


@pytest.fixture
def distributions(tmp_path):
    root = tmp_path / "dist"
    root.mkdir()
    version = "0.1.2b1"
    metadata = (
        f"Name: idlestop\nVersion: {version}\nRequires-Dist: httpx>=0.27,<0.29\n"
        'Requires-Dist: boto3; extra == "aws"\n\n'
    )
    with zipfile.ZipFile(root / f"idlestop-{version}-py3-none-any.whl", "w") as wheel:
        wheel.writestr(f"idlestop-{version}.dist-info/METADATA", metadata)
        wheel.writestr("idlestop/__init__.py", 'raise AssertionError("must not import package")')
        wheel.writestr("idlestop/data/beta/index.html", '<html lang="en">Offline guide</html>')
        wheel.writestr("idlestop/data/beta/guide.md", "# Beta\n")
        wheel.writestr("idlestop/data/beta/sources.json", json.dumps({"version": version}))
    with tarfile.open(root / f"idlestop-{version}.tar.gz", "w:gz") as source:
        member = tarfile.TarInfo(f"idlestop-{version}/PKG-INFO")
        member.size = len(metadata.encode())
        source.addfile(member, io.BytesIO(metadata.encode()))
    return root


def create(root, output):
    return BUILD["create_bundle"](root, output, "a" * 40)


def unpack(distributions, tmp_path):
    output, folder = tmp_path / "beta.zip", tmp_path / "unpacked"
    result = create(distributions, output)
    with zipfile.ZipFile(output) as archive:
        assert all(n == Path(n).name for n in archive.namelist())
        assert all((m.external_attr >> 16) & 0o777 == 0o600 for m in archive.infolist())
        archive.extractall(folder)
    return folder, result


def verify(folder):
    return subprocess.run(
        [sys.executable, str(folder / "verify_bundle.py")],
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_bundle_verifies_exact_artifacts_without_import_or_install(distributions, tmp_path):
    folder, result = unpack(distributions, tmp_path)
    assert result["version"] == "0.1.2b1"
    requirements = (folder / "requirements.txt").read_text()
    assert "httpx" in requirements and "boto3" not in requirements
    run = verify(folder)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "pending" in run.stdout
    assert (folder / "README.html").exists()


def test_bundle_is_deterministic_and_never_overwrites_existing_output(distributions, tmp_path):
    first, second = tmp_path / "one.zip", tmp_path / "two.zip"
    assert create(distributions, first) == create(distributions, second)
    assert first.read_bytes() == second.read_bytes()
    with pytest.raises(FileExistsError):
        create(distributions, first)
    assert first.read_bytes() == second.read_bytes()


@pytest.mark.parametrize("kind", ["modified_file", "missing_manifest_entry", "unsafe_name"])
def test_local_verifier_rejects_changed_or_incomplete_bundles(distributions, tmp_path, kind):
    folder, _ = unpack(distributions, tmp_path)
    if kind == "modified_file":
        (folder / "README.html").write_text("changed")
    else:
        path = folder / "manifest.json"
        manifest = json.loads(path.read_text())
        if kind == "missing_manifest_entry":
            manifest["files"].pop("idlestop-0.1.2b1-py3-none-any.whl")
        else:
            manifest["files"]["../outside"] = "0" * 64
        path.write_text(json.dumps(manifest))
    assert verify(folder).returncode != 0


@pytest.mark.parametrize("kind", ["missing_wheel", "wrong_filename", "wrong_source", "wrong_docs"])
def test_preparation_rejects_mixed_or_incomplete_distributions(distributions, tmp_path, kind):
    wheel = distributions / "idlestop-0.1.2b1-py3-none-any.whl"
    if kind == "missing_wheel":
        wheel.unlink()
    elif kind == "wrong_filename":
        wheel.rename(distributions / "idlestop-0.1.1-py3-none-any.whl")
    elif kind == "wrong_source":
        source = distributions / "idlestop-0.1.2b1.tar.gz"
        with tarfile.open(source, "w:gz") as archive:
            data = b"Name: idlestop\nVersion: 0.1.1\n\n"
            member = tarfile.TarInfo("idlestop-0.1.2b1/PKG-INFO")
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    else:
        with zipfile.ZipFile(wheel) as archive:
            data = {n: archive.read(n) for n in archive.namelist()}
        data["idlestop/data/beta/sources.json"] = b'{"version":"0.1.1"}'
        with zipfile.ZipFile(wheel, "w") as archive:
            for name, content in data.items():
                archive.writestr(name, content)
    with pytest.raises(ValueError):
        create(distributions, tmp_path / "blocked.zip")
    assert not (tmp_path / "blocked.zip").exists()
