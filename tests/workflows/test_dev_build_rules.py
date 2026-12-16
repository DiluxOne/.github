"""The development-build flow (#1128): one rule in the organisation's block
linking to its section (C1), and the section itself, word for word as the
maintainer approved it, in docs/plugin-releases.md (C2)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANCHOR = ("https://github.com/DiluxOne/.github/blob/main/docs/plugin-releases.md"
          "#development-builds-and-how-diluxones-own-sites-use-them")


def block(path):
    """The dx:org block of PATH, markers included."""
    text = (ROOT / path).read_text(encoding="utf-8")
    found = re.search(r"<!-- dx:org:start.*?<!-- dx:org:end -->", text, re.S)
    assert found, path
    return found.group(0)


def rules(text):
    """The numbered rules of a block: {number: its text, folded}."""
    found, current = {}, None
    for line in text.splitlines():
        m = re.match(r"^(\d+)\. (.*)", line)
        if m:
            current = int(m.group(1))
            found[current] = m.group(2)
        elif current is not None and line.strip() and not line.startswith("<!--"):
            found[current] += " " + line.strip()
    return found


def test_the_block_has_one_rule_linking_to_the_dev_build_section():
    linking = [n for n, text in rules(block("agents-block.md")).items() if ANCHOR in text]
    assert len(linking) == 1, linking


def test_agents_md_carries_the_same_block():
    assert block("AGENTS.md") == block("agents-block.md")


# The section the maintainer approved on #1128, word for word.
HEADING = "### Development builds, and how DiluxOne's own sites use them"
SECTION = """
Every push to `main` of a DiluxOne plugin publishes a **development build**: a zip of the plugin as it is on `main`, versioned `X.Y.Z-dev.N`, on the repository's Releases page under the tag `dev`. It is a pre-release. It is not on wordpress.org, and it is replaced by the next push. Anyone can install it: download the zip, then in WordPress go to *Plugins → Add New → Upload Plugin*. A site running `X.Y.Z-dev.N` counts as an active install of the plugin. When `X.Y.Z` is published on wordpress.org, WordPress offers that site the update as for any other plugin, because the release is newer than its development builds.

**DiluxOne's own sites run every plugin this way first.** Every site in the DiluxOne environment that uses DiluxOne plugins (for example pablodiloreto.com and conosur.tech) tries each new development build before anyone else gets it:

1. The development build is installed in the site's **local environment** first, the way that site's repository installs anything.
2. The maintainer tries it there. **Nothing is published without the maintainer's OK**, neither on wordpress.org nor in the Pro plugins' distribution.
3. Once the version is published, the site's local environment updates to it, and production gets it **only through the site's image**, like any other change to the site.

Production may run a development build for a while, as long as it got there through the image. Nothing is ever installed by hand in production, and production changes only when the maintainer asks for it.
"""
DOC = "docs/plugin-releases.md"


def folded(text):
    return " ".join(text.split())


def test_the_doc_holds_the_approved_section_word_for_word():
    assert (ROOT / DOC).is_file(), DOC
    text = (ROOT / DOC).read_text(encoding="utf-8")
    assert HEADING + "\n" in text
    assert folded(HEADING + SECTION) in folded(text)


def test_readme_and_versioning_link_the_doc():
    assert "(docs/plugin-releases.md" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "(plugin-releases.md" in (ROOT / "docs/versioning.md").read_text(encoding="utf-8")
