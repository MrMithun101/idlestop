"""Exercise installed entry points and literal README commands, never a source checkout.

The GPU/provider blocks use explicitly labeled synthetic prerequisites; this does
not establish real NVML, credentials, storage persistence or cloud shutdown.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import importlib.metadata
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def run(command: str, env: dict[str, str], *, timeout: int = 45) -> str:
    result = subprocess.run(
        ["/bin/sh", "-c", command],
        input="\nnone\n\n",  # init: unknown/table price, no channel, no hook
        text=True,
        capture_output=True,
        env=env,
        timeout=timeout,
    )
    if result.returncode:
        raise RuntimeError(f"Command failed: {command}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def block(readme: str, kind: str, name: str) -> list[str]:
    match = re.search(rf"<!-- {kind}:{name} -->\s*```sh\n(.*?)```", readme, re.DOTALL)
    assert match is not None, f"README block missing: {kind}:{name}"
    commands = match.group(1).strip().splitlines()
    assert 0 < len(commands) <= 5
    return commands


def verify_installed_files(root: Path, manifest: dict[str, object]) -> Path:
    """Hash every reviewed wheel file before importing any package code."""
    assert os.getuid() != 0, "Release runtime must be unprivileged"
    assert importlib.metadata.version("idlestop") == manifest["version"]
    distribution = importlib.metadata.distribution("idlestop")
    wheel_path = root / str(manifest["wheel"])
    assert hashlib.sha256(wheel_path.read_bytes()).hexdigest() == manifest["wheel_sha256"]
    with zipfile.ZipFile(wheel_path) as wheel:
        record = next(name for name in wheel.namelist() if name.endswith("/RECORD"))
        for name, digest, _size in csv.reader(io.StringIO(wheel.read(record).decode())):
            if digest:
                algorithm, expected = digest.split("=", 1)
                assert algorithm == "sha256"
                content = Path(distribution.locate_file(name)).read_bytes()
                actual = (
                    base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode().rstrip("=")
                )
                assert actual == expected, f"Installed file differs from reviewed wheel: {name}"
    package = Path(importlib.metadata.distribution("idlestop").locate_file("idlestop"))
    assert "site-packages" in str(package), "Editable/source install is not acceptance"
    return package


def main() -> None:
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "release-manifest.json").read_text())
    readme = (root / "README.md").read_text()
    package = verify_installed_files(root, manifest)
    from idlestop import __version__

    assert __version__ == manifest["version"]
    base = {**os.environ, "NO_COLOR": "1", "PIP_NO_INDEX": "1"}
    base.pop("PYTHONPATH", None)
    results: dict[str, object] = {}
    # Documentation is available from the reviewed wheel without private GitHub.
    documentation = package / "data/beta"
    docs_manifest = json.loads((documentation / "sources.json").read_text())
    assert docs_manifest["version"] == __version__
    page = (documentation / "index.html").read_text()
    assert "<script" not in page.lower() and "<img" not in page.lower()
    assert "Supervised dry-run beta" in page and "Disposable RunPod acceptance" in page
    assert {"docs/beta-guide.md", "docs/manual-runpod-check.md", "docs/upgrading.md"} <= {
        row["path"] for row in docs_manifest["documents"]
    }
    results["bundled_documentation"] = {
        "version": __version__,
        "guide_count": len(docs_manifest["documents"]),
        "sha256": hashlib.sha256((documentation / "index.html").read_bytes()).hexdigest(),
        "self_contained": True,
        "private_github_not_required": True,
    }

    vast = subprocess.run(
        [sys.executable, str(root / "check_vast_memory.py")],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    results["vast_installed_adapter"] = json.loads(vast.stdout)
    with tempfile.TemporaryDirectory(prefix="idlestop-release-") as temporary:
        base["HOME"] = temporary
        base["IDLESTOP_HOME"] = str(Path(temporary) / "offline")
        offline = "\n".join(
            run(command, base) for command in block(readme, "quickstart", "offline")
        )
        assert "$15.00" in offline and "$14.67" in offline
        assert not Path(base["IDLESTOP_HOME"]).exists(), "Demo wrote runtime state"
        results["offline"] = "literal README commands; $15.00 / $14.67 estimates"
        staggered = run("idlestop demo multi_gpu_staggered --seconds 0 --price 2", base)
        assert (
            "Estimated qualified-idle waste: $0.00; estimated would-have-saved: $0.00" in staggered
        )
        assert not Path(base["IDLESTOP_HOME"]).exists()
        results["staggered_gpu_demo"] = "bundled fixture; exact zero machine waste and savings"
        sentinel = Path(temporary) / "forbidden-provider-action"
        for name in ("runpod", "aws", "linux"):
            home = Path("/workspace/.idlestop") if name == "runpod" else Path(temporary) / name
            env = {
                **base,
                "IDLESTOP_HOME": str(home),
                "PYTHONPATH": str(root / "fixtures"),
                "IDLESTOP_RELEASE_FIXTURES": "synthetic-only",
                "IDLESTOP_RELEASE_ACTION_SENTINEL": str(sentinel),
            }
            if name == "runpod":
                env["RUNPOD_POD_ID"] = "release-synthetic"
            else:
                env.pop("RUNPOD_POD_ID", None)
            try:
                # Run in one shell so export is preserved verbatim.
                output = run("\nset -e\n" + "\n".join(block(readme, "quickstart", name)), env)
                assert "DRY RUN" in output and "Configuration valid" in output
                status = json.loads(run("idlestop status --json", env))
                assert status["mode"] == "DRY RUN"
                assert (
                    status["provider"] == {"runpod": "runpod", "aws": "aws", "linux": "none"}[name]
                )
                results[name] = "literal README block; SYNTHETIC GPU/provider prerequisites"
            finally:
                if (home / "idlestop.pid").exists():
                    run("idlestop stop", env)
            assert not (home / "idlestop.pid").exists()
        # The actual startup wrapper must preserve argv and reject enforcement.
        wrapper_home = Path(temporary) / "wrapper"
        env.update(IDLESTOP_HOME=str(wrapper_home), RUNPOD_POD_ID="release-synthetic")
        try:
            assert "application argv preserved" in run(
                f"/bin/sh {root / 'runpod-start.sh'} python -c "
                '\'import sys; assert sys.argv[1] == "argument with spaces"; '
                'print("application argv preserved")\' "argument with spaces"',
                env,
            )
        finally:
            if (wrapper_home / "idlestop.pid").exists():
                run("idlestop stop", env)
        config_path = wrapper_home / "config.yaml"
        config_path.write_text(config_path.read_text().replace("enforce: false", "enforce: true"))
        refused = subprocess.run(
            ["/bin/sh", str(root / "runpod-start.sh"), "true"],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert refused.returncode != 0 and "dry-run" in refused.stderr
        assert not (wrapper_home / "idlestop.pid").exists()
        assert not sentinel.exists(), "A quickstart attempted a provider action"
        results["startup_wrapper"] = "argv preserved; enforcing config refused; monitor cleaned up"
    print(
        json.dumps(
            {
                "version": __version__,
                "uid": os.getuid(),
                "installed_package": str(package),
                "wheel_sha256": manifest["wheel_sha256"],
                "installed_files_match_reviewed_wheel": True,
                "source_commit": manifest["source_commit"],
                "checks": results,
                "live_gpu_or_provider_verified": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
