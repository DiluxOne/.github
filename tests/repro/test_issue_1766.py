"""#1766: the sweep's guard must read who added or removed a blocker from
GitHub's REST timeline as GitHub gives it: the other issue under `blocked_by`."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
TIMELINE = f"repos/{REPO}/issues/5/timeline?per_page=100"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def events_of(tmp_path, kind, actor):
    """The events Reader.timeline reads from a REST timeline of one change."""
    depends = load("depends")
    issue = {"id": 4242, "number": 42, "repository_url": f"https://api.github.com/repos/{REPO}"}
    fixture = tmp_path / "api.json"
    fixture.write_text(json.dumps({
        f"repos/{REPO}": {"private": False},
        TIMELINE: [{"event": kind, "actor": {"login": actor}, "blocked_by": issue}],
    }))
    return depends, depends.Reader(REPO, fixture=str(fixture)).timeline(REPO, 5)


def test_a_blocker_added_by_someone_who_decides_is_kept_and_sealed(tmp_path):
    depends, events = events_of(tmp_path, "blocked_by_added", "boss")
    got = depends.guard(["o/r#1"], ["o/r#1", "o/r#42"], events, lambda who: who == "boss")
    assert got == {"seal": ["o/r#1", "o/r#42"], "undo": []}


def test_a_blocker_removed_by_someone_who_decides_stays_removed_and_unsealed(tmp_path):
    depends, events = events_of(tmp_path, "blocked_by_removed", "boss")
    got = depends.guard(["o/r#1", "o/r#42"], ["o/r#1"], events, lambda who: who == "boss")
    assert got == {"seal": ["o/r#1"], "undo": []}


def test_a_blocker_added_by_someone_who_does_not_decide_is_undone_naming_them(tmp_path):
    depends, events = events_of(tmp_path, "blocked_by_added", "eve")
    got = depends.guard(["o/r#1"], ["o/r#1", "o/r#42"], events, lambda who: who == "boss")
    assert got == {"seal": ["o/r#1"], "undo": [{"op": "remove", "ref": "o/r#42", "actor": "eve"}]}
