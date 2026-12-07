"""Install/download calls are intercepted; no package or network is changed."""

import hashlib
import json
import runpy
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest


@pytest.fixture
def installer(tmp_path, monkeypatch):
    install = runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "scripts/install_release_wheel.py")
    )["install"]
    calls = []
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", "https://example.invalid/must-not-be-used")

    def fake_pip(argv, **kwargs):
        calls.append((argv, kwargs))
        if "download" in argv:
            destination = Path(argv[argv.index("--dest") + 1])
            for wheel in (tmp_path / "index").glob("*.whl"):
                shutil.copyfile(wheel, destination / wheel.name)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(subprocess, "run", fake_pip)
    return install, calls


def reviewed(root, version="0.1.1", metadata_version=None):
    root.mkdir(parents=True, exist_ok=True)
    name = f"idlestop-{version}-py3-none-any.whl"
    path = root / name
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr(
            f"idlestop-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: idlestop\nVersion: {metadata_version or version}\n",
        )
        wheel.writestr("idlestop/__init__.py", "raise AssertionError('must not execute')\n")
    manifest = {
        "version": version,
        "wheel": name,
        "wheel_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    (root / "release-manifest.json").write_text(json.dumps(manifest))
    return path, manifest


@pytest.mark.parametrize("version", ["0.1.0", "0.1.1", "0.1.2.dev1"])
@pytest.mark.parametrize("source", ["local", "testpypi"])
def test_installs_reviewed_version_once_from_verified_file(installer, tmp_path, version, source):
    install, calls = installer
    context = tmp_path / "context"
    wheel, manifest = reviewed(context, version)
    index = tmp_path / "index"
    index.mkdir()
    shutil.copyfile(wheel, index / wheel.name)
    result = install(context, source)
    assert result["version"] == version and result["wheel_sha256"] == manifest["wheel_sha256"]
    assert len(calls) == (2 if source == "testpypi" else 1)
    if source == "testpypi":
        download = calls[0][0]
        assert download[-1] == f"idlestop=={version}"
        assert download[download.index("--index-url") + 1] == "https://test.pypi.org/simple/"
        assert "--no-deps" in download and "--only-binary=:all:" in download
    command = calls[-1][0]
    assert "install" in command and "--no-index" in command and "--no-deps" in command
    assert Path(command[-1]).name == wheel.name
    for _, kwargs in calls:
        assert "PIP_EXTRA_INDEX_URL" not in kwargs["env"]
        assert kwargs["env"]["PIP_CONFIG_FILE"]


@pytest.mark.parametrize("problem", ["hash", "filename", "extra_wheel", "missing", "metadata"])
def test_bad_download_is_never_installed(installer, tmp_path, problem):
    install, calls = installer
    context = tmp_path / "context"
    wheel, _ = reviewed(context, metadata_version="9.9.9" if problem == "metadata" else None)
    index = tmp_path / "index"
    index.mkdir()
    target = index / ("wrong.whl" if problem == "filename" else wheel.name)
    if problem != "missing":
        shutil.copyfile(wheel, target)
    if problem == "hash":
        target.write_bytes(b"unreviewed bytes")
    if problem == "extra_wheel":
        shutil.copyfile(wheel, index / "unexpected.whl")
    with pytest.raises(ValueError):
        install(context, "testpypi")
    assert len(calls) == 1 and "download" in calls[0][0]


@pytest.mark.parametrize(
    "change",
    [{"wheel": "../outside.whl"}, {"version": "0.1.1 --evil"}, {"wheel_sha256": "not-a-digest"}],
)
def test_invalid_manifest_never_invokes_pip(installer, tmp_path, change):
    install, calls = installer
    _, manifest = reviewed(tmp_path)
    (tmp_path / "release-manifest.json").write_text(json.dumps({**manifest, **change}))
    with pytest.raises(ValueError, match="Invalid release manifest"):
        install(tmp_path, "local")
    assert not calls
