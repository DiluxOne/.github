"""docs/workflows.md names every workflow of this repository (AGENTS.md:
the docs stay in step with the workflows). A row lost in an edit or a
merge of its neighbour (#1497's review) fails here, not in a review."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_workflow_is_named_in_docs_workflows():
    doc = (ROOT / "docs" / "workflows.md").read_text(encoding="utf-8")
    missing = sorted(
        p.name
        for p in (ROOT / ".github" / "workflows").glob("*.yml")
        if f"`{p.name}`" not in doc
    )
    assert not missing, f"docs/workflows.md does not name: {', '.join(missing)}"
