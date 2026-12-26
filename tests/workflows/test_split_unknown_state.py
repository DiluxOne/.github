"""#1357 C5: given GitHub failing when a part's state is asked, when the
order is decided, then the state is unknown, nothing that depends on it
starts, and it is asked again on the next pass.

scripts/split.py's order with stand-ins for GitHub, and its reader of a
part's state, depends.py's, on a fixture of GitHub's API that fails."""
import importlib.util
import json

from steps import ROOT

spec = importlib.util.spec_from_file_location("split_c5", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

BODY = split.sample_prd(11)
REC = split.record(split.sample_proposal(11), {"P1": 21, "P2": 22}, "o/r")  # P2 depends on P1
A, B = "o/r#21", "o/r#22"


def io(read, started):
    def start(key):
        started.append(key)
        return True
    return {"read": read, "busy": lambda repo, n: False, "cost": lambda repo, n: 0, "start": start,
            "validate": lambda row, c: True, "close": lambda: (_ for _ in ()).throw(AssertionError("closed")),
            "create": lambda t, b: (_ for _ in ()).throw(AssertionError("opened")), "link": lambda n: None}


def failing(repo, n):
    if n == 21:
        raise RuntimeError("HTTP 502 Bad Gateway")
    return "open"


def test_a_state_github_cannot_give_is_unknown_and_holds_what_depends_on_it():
    started = []
    rec, waits, _ = split.sweep_pass(REC, BODY, io(failing, started))
    assert {r["key"]: r["state"] for r in rec["parts"]} == {A: "unknown", B: "open"}
    assert started == []  # neither A, unknown, nor B, which depends on it
    # Never taken as done: the parent neither closes nor opens another part.
    assert split.end(rec, list(split.criteria(BODY)), lambda row, c: True)[0] == "wait"
    assert "unknown" in split.table(rec)


def test_it_is_asked_again_on_the_next_pass():
    started = []
    rec, _, _ = split.sweep_pass(REC, BODY, io(failing, started))
    asked = []

    def read(repo, n):
        asked.append(n)
        return "merged" if n == 21 else "open"
    rec, _, _ = split.sweep_pass(rec, BODY, io(read, started))
    assert 21 in asked
    assert {r["key"]: r["state"] for r in rec["parts"]} == {A: "merged", B: "started"}
    assert started == [B]


def test_a_merged_part_stays_merged_when_github_fails_later():
    merged = json.loads(json.dumps(REC))
    merged["parts"][0]["state"] = "merged"
    rec, _, _ = split.sweep_pass(merged, BODY, io(failing, []), with_end=False)
    assert rec["parts"][0]["state"] == "merged"


def test_the_reader_says_unknown_when_github_fails(tmp_path):
    """depends.py's reader, on a fixture of GitHub's API where the part
    cannot be read: unknown, never open, merged nor dropped."""
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps({"repos/o/r": {"private": False},
                              "repos/o/r/issues/22": {"number": 22, "state": "closed", "state_reason": "completed"},
                              "closing o/r#22": [{"number": 30, "merged": True}],
                              "repos/o/r/issues/21": None}), encoding="utf-8")
    rd = split._load("depends_c5", "depends.py").Reader("o/r", str(fx))
    read = split.read_part(rd)
    assert split.state_of(read, {"repo": "o/r", "number": 21}) == "unknown"
    assert split.state_of(read, {"repo": "o/r", "number": 22}) == "merged"
