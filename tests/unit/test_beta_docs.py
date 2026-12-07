"""Offline docs remain navigable, safe to open and independent of private records."""

import json
import runpy
from html.parser import HTMLParser
from pathlib import Path

import pytest

BUILDER = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_beta_docs.py"))


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids, self.links, self.assets = [], [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            self.ids.append(values["id"])
        if tag == "a":
            self.links.append(values.get("href", ""))
        if tag in {"script", "img", "iframe", "link", "object", "embed"}:
            self.assets.append(tag)


@pytest.fixture
def docs_root(tmp_path):
    (tmp_path / "src/idlestop").mkdir(parents=True)
    (tmp_path / "src/idlestop/__init__.py").write_text('__version__ = "0.1.2b1"\n')
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text(
        "# Same\n\n[Guide](docs/guide.md#read-it)\n\n# Same\n\n[Repeat](#same-1)\n"
    )
    (tmp_path / "docs/guide.md").write_text("# Read it\n\n[Back](../README.md#same)\n")
    return tmp_path


def build(root):
    return BUILDER["build_documentation"](root, ("README.md", "docs/guide.md"))


def test_internal_links_and_duplicate_headings_resolve_without_assets(docs_root):
    output = build(docs_root)
    page = Page(output["index.html"].decode())
    assert len(page.ids) == len(set(page.ids))
    assert all(link[1:] in page.ids for link in page.links if link.startswith("#"))
    assert not page.assets
    assert "doc-readme-md--same-1" in page.ids
    assert b"index.html#doc-readme-md--same-1" in output["guide.md"]
    assert json.loads(output["sources.json"])["version"] == "0.1.2b1"


def test_private_unselected_files_are_not_read_or_embedded(docs_root):
    (docs_root / "private.md").write_text("PRIVATE_SENTINEL")
    with (docs_root / "README.md").open("a") as stream:
        stream.write("\n[Internal](private.md)\n")
    output = build(docs_root)
    assert b"PRIVATE_SENTINEL" not in output["index.html"]
    assert b'href="#repository-only"' in output["index.html"]
    assert "private.md" not in {d["path"] for d in json.loads(output["sources.json"])["documents"]}


def test_raw_html_and_images_cannot_load_or_execute_when_opened(docs_root):
    with (docs_root / "README.md").open("a") as stream:
        stream.write("\n<script>alert(1)</script>\n\n![Picture](https://example.org/pixel.gif)\n")
    output = build(docs_root)["index.html"].decode()
    assert not Page(output).assets
    assert "&lt;script&gt;" in output and "Image omitted" in output
    assert "Content-Security-Policy" in output


def test_changed_public_guide_changes_manifest_and_output(docs_root):
    before = build(docs_root)
    with (docs_root / "docs/guide.md").open("a") as stream:
        stream.write("\nNew reviewed guidance.\n")
    after = build(docs_root)
    assert before["sources.json"] != after["sources.json"]
    assert before["index.html"] != after["index.html"]
    assert build(docs_root) == after


def test_broken_bundled_anchor_blocks_generation(docs_root):
    (docs_root / "README.md").write_text("[Missing](docs/guide.md#missing)\n")
    with pytest.raises(ValueError, match="Missing bundled anchor"):
        build(docs_root)
