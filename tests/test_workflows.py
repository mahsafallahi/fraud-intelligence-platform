"""Phase 9 C4: the GitHub workflows, read as text (design §13, stop condition S10)."""

import re

import pytest

from tests.conftest import PROJECT_ROOT

WF = PROJECT_ROOT / ".github" / "workflows"
PAGES = WF / "pages.yml"
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$", re.M)
ALLOWED_SITE = {".html", ".css", ".woff2", ".ttf", ".md", ".txt"}


def code(path):
    return "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))


def block(text: str, key: str, indent: int) -> dict:
    """The `key:` mapping at the given indent, as {name: value} (one level, text only)."""
    lines = text.splitlines()
    i = next(n for n, line in enumerate(lines) if line == " " * indent + key + ":")
    out = {}
    for line in lines[i + 1:]:
        if not line.startswith(" " * (indent + 2)) or line.startswith(" " * (indent + 3)):
            if line.strip() and not line.startswith(" " * (indent + 3)):
                break
            continue
        k, _, v = line.strip().partition(":")
        out[k] = v.strip()
    return out


@pytest.mark.parametrize("name", ["ci.yml", "pages.yml"])
def test_every_action_is_pinned_by_sha(name):
    uses = USES.findall(code(WF / name))
    assert uses, name
    for ref, comment in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", ref), ref
        assert re.search(r"# v\d+\.\d+\.\d+", comment), (ref, comment)


def test_pages_pins_are_the_verified_ones():
    refs = dict(r.split("@") for r, _ in USES.findall(code(PAGES)))
    assert refs == {"actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
                    "actions/configure-pages": "45bfe0192ca1faeb007ade9deae92b16b8254a0d",
                    "actions/upload-pages-artifact": "fc324d3547104276b827a68afc52ff2a11cc49c9",
                    "actions/deploy-pages": "368f82528645a54fb793d4d04e342629a3f51346"}
    ci = dict(r.split("@") for r, _ in USES.findall(code(WF / "ci.yml")))
    assert ci["actions/checkout"] == refs["actions/checkout"]                 # same checkout as ci.yml


def test_pages_trigger_permissions_and_limits():
    text = code(PAGES)
    on = text[text.index("\non:") + 1:text.index("\npermissions:")]
    assert on.split() == ["on:", "workflow_dispatch:"]                         # manual only
    assert block(text, "permissions", 0) == {"contents": "read"}
    assert block(text, "permissions", 4) == {"contents": "read", "pages": "write", "id-token": "write"}
    assert text.count("permissions:") == 2 and text.count("write") == 2
    assert "timeout-minutes: 10" in text and "persist-credentials: false" in text
    assert "group: pages" in text and "cancel-in-progress: false" in text
    assert re.search(r"path: site\s*\n\s*include-hidden-files: true", text)
    assert "test -f site/index.html" in text
    for kind in ("*.html", "*.css", "*.woff2", "*.ttf", "*.md", "*.txt", ".nojekyll"):
        assert f"'{kind}'" in text


def test_ci_permissions_unchanged():
    text = code(WF / "ci.yml")
    assert block(text, "permissions", 0) == {"contents": "read"}
    assert "pages:" not in text and "id-token" not in text


def test_the_guard_accepts_the_committed_site_and_its_rule_would_catch_a_data_file():
    files = [p for p in (PROJECT_ROOT / "site").rglob("*") if p.is_file()]
    assert (PROJECT_ROOT / "site" / "index.html").is_file() and len(files) > 10
    ok = lambda p: p.suffix in ALLOWED_SITE or p.name == ".nojekyll"         # noqa: E731
    assert all(ok(p) for p in files), [p.name for p in files if not ok(p)]
    assert not ok(PROJECT_ROOT / "site" / "scores.parquet") and not ok(PROJECT_ROOT / "site" / "x.json")


def test_site_md_shows_the_committed_workflow():
    doc = (PROJECT_ROOT / "docs" / "site.md").read_text(encoding="utf-8")
    shown = doc.split("```yaml\n", 1)[1].split("```", 1)[0]
    assert shown == PAGES.read_text(encoding="utf-8")
    assert "@v4" not in doc and "@v5" not in doc and "@v3" not in doc
