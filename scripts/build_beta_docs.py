"""Build deterministic, self-contained beta docs; never load them in the monitor.

Renderer API: https://markdown-it-py.readthedocs.io/en/latest/using.html
Only reviewed public guides/examples are embedded; internal records are excluded.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import html
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

SOURCES = (
    "docs/beta-guide.md",
    "docs/manual-runpod-check.md",
    "docs/beta-feedback.md",
    "docs/beta-results.md",
    "README.md",
    "docs/configuration.md",
    "docs/usage.md",
    "docs/safety.md",
    "docs/providers.md",
    "docs/notifications.md",
    "docs/upgrading.md",
    "docs/costs.md",
    "docs/diagnosis.md",
    "docs/attribution.md",
    "docs/exporter.md",
    "docs/log-rotation.md",
    "docs/runpod-startup.md",
    "docs/systemd.md",
    "docs/promql.md",
    "docs/manual-vast-check.md",
    "docs/manual-gpu-check.md",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    "LICENSE",
    "scripts/runpod-start.sh",
    "docs/systemd/idlestop.service",
    "docs/logrotate.conf.example",
    "docs/prometheus-rules.yml",
    "docs/prometheus.yml",
)
OUTPUT = Path("src/idlestop/data/beta")


def slug(value: str) -> str:
    return re.sub(r"[^\w\- ]", "", value.lower()).replace(" ", "-")


def package_version(root: Path) -> str:
    for node in ast.parse((root / "src/idlestop/__init__.py").read_text()).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets
        ):
            value = ast.literal_eval(node.value)
            assert isinstance(value, str)
            return value
    raise ValueError("Package version missing")


def build_documentation(root: Path, sources: tuple[str, ...] = SOURCES) -> dict[str, bytes]:
    version = package_version(root)
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    # No image can initiate a remote request when a user opens the manual.
    md.renderer.rules["image"] = lambda tokens, index, *_: (
        '<span class="image-note">[Image omitted from offline manual: '
        + html.escape(tokens[index].content)
        + "]</span>"
    )
    ids = {name: "doc-" + slug(name.replace("/", " ").replace(".", " ")) for name in sources}
    parsed = {}
    anchors = set(ids.values()) | {"contents", "repository-only"}
    manifest = []
    for name in sources:
        raw = (root / name).read_bytes()
        manifest.append(
            {"path": name, "sha256": hashlib.sha256(raw).hexdigest(), "section": ids[name]}
        )
        if Path(name).suffix != ".md":
            parsed[name] = None
            continue
        text = re.sub(r"<!--.*?-->", "", raw.decode("utf-8"), flags=re.S)
        tokens = md.parse(text)
        counts: dict[str, int] = {}
        for index, token in enumerate(tokens):
            if token.type == "heading_open":
                title = "".join(
                    c.content
                    for c in tokens[index + 1].children or []
                    if c.type in {"text", "code_inline"}
                )
                base = slug(title)
                number = counts.get(base, 0)
                counts[base] = number + 1
                anchor = ids[name] + "--" + base + (f"-{number}" if number else "")
                token.attrSet("id", anchor)
                anchors.add(anchor)
        parsed[name] = tokens
    sections = []
    for name in sources:
        tokens = parsed[name]
        if tokens is None:
            body = "<pre><code>" + html.escape((root / name).read_text()) + "</code></pre>"
        else:
            for token in tokens:
                for child in token.children or []:
                    if child.type != "link_open":
                        continue
                    href = child.attrGet("href") or ""
                    url = urlsplit(href)
                    if url.scheme or url.netloc:
                        continue
                    target = (
                        ((root / name).parent / unquote(url.path)).resolve()
                        if url.path
                        else root / name
                    )
                    try:
                        local = target.relative_to(root.resolve()).as_posix()
                    except ValueError:
                        local = ""
                    if local not in ids:
                        child.attrSet("href", "#repository-only")
                        child.attrSet("title", "Optional repository-only reference: " + href)
                        continue
                    anchor = ids[local] + ("--" + unquote(url.fragment) if url.fragment else "")
                    if anchor not in anchors:
                        raise ValueError(f"Missing bundled anchor: {name}: {href}")
                    child.attrSet("href", "#" + anchor)
            body = md.renderer.render(tokens, md.options, {})
        sections.append(
            f'<section id="{ids[name]}"><p class="source">{html.escape(name)}</p>'
            + body
            + '<p><a href="#contents">Back to contents</a></p></section>'
        )
    navigation = "".join(f'<li><a href="#{ids[n]}">{html.escape(n)}</a></li>' for n in sources)
    page = (
        """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy"
content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>idlestop VERSION — supervised beta manual</title><style>
:root{color-scheme:light dark}
body{font:17px/1.6 system-ui,sans-serif;max-width:78rem;margin:auto;padding:2rem}
a{color:light-dark(#174d9b,#99c7ff)}h1,h2,h3{line-height:1.25}
section{margin:4rem 0;border-top:1px solid #888;padding-top:1rem}
pre{overflow:auto;padding:1rem;background:light-dark(#f2f4f7,#222);border:1px solid #888;
border-radius:6px;font-size:.88rem}
code{font-family:ui-monospace,monospace}
table{border-collapse:collapse;display:block;overflow:auto;max-width:100%;font-size:.95rem}
th,td{padding:.55rem;border:1px solid #888;text-align:left;vertical-align:top}
blockquote{border-left:4px solid #888;padding-left:1rem}
.source,.image-note{font-size:.9rem;opacity:.8}.notice{padding:1rem;border:2px solid #888}
nav ul{columns:2;column-width:25rem}
</style></head><body><h1>idlestop VERSION — supervised beta manual</h1>
<p class="notice">RunPod live validation and independent-user feedback are pending.
Independent beta users stay in dry run.
This file works offline with no scripts, remote images, fonts or styles.
Core guides are included below. External links open only when selected;
private GitHub links may require access.</p>
<nav id="contents"><h2>Contents</h2><ul>NAVIGATION</ul></nav>
SECTIONS
<section id="repository-only"><h2>Optional repository-only reference</h2>
<p>The selected source/internal record is outside this operational manual
and may require private GitHub access. Core setup, safety, RunPod trial,
troubleshooting, feedback and recovery guides are all in the contents above.
Ask your supervisor through the invitation channel if you need an optional source file.</p>
<a href="#contents">Back to contents</a></section></body></html>
""".replace("VERSION", html.escape(version))
        .replace("NAVIGATION", navigation)
        .replace("SECTIONS", "\n".join(sections))
    )

    # The entry Markdown also works next to the installed HTML, rather than
    # linking back to source-tree paths unavailable to unauthenticated testers.
    def entry_link(match):
        href = match.group(2)
        url = urlsplit(href)
        if url.scheme or url.netloc:
            return match.group(0)
        target = (
            ((root / sources[0]).parent / unquote(url.path)).resolve()
            if url.path
            else root / sources[0]
        )
        try:
            local = target.relative_to(root.resolve()).as_posix()
        except ValueError:
            local = ""
        anchor = ids.get(local, "repository-only")
        if local in ids and url.fragment:
            anchor += "--" + unquote(url.fragment)
        return match.group(1) + "index.html#" + anchor + match.group(3)

    entry = re.sub(r"(\[[^\]]*\]\()([^\s)]+)(\))", entry_link, (root / sources[0]).read_text())
    return {
        "index.html": page.encode("utf-8"),
        "guide.md": entry.encode("utf-8"),
        "sources.json": (
            json.dumps(
                {"version": version, "renderer": "markdown-it-py==3.0.0", "documents": manifest},
                indent=2,
            )
            + "\n"
        ).encode("utf-8"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    for name, content in build_documentation(root).items():
        path = root / OUTPUT / name
        if args.check:
            if not path.exists() or path.read_bytes() != content:
                raise SystemExit("Bundled docs are stale; run python scripts/build_beta_docs.py")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print(
        "Bundled beta documentation is current"
        if args.check
        else "Built bundled beta documentation"
    )


if __name__ == "__main__":
    main()
