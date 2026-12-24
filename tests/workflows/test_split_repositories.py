"""#1357 C7: given a record whose rows name two repositories, the functions
that read it and decide the next part answer by each row's repository,
with no change of format.

The record's two parts share their number (#1) in two repositories: a
function that assumed this one, or keyed a row by its number or its
repository alone, would mix them up."""
import importlib.util
import json

from steps import ROOT

spec = importlib.util.spec_from_file_location("split_c7", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

BODY = split.sample_prd(11)
IDS = list(split.criteria(BODY))
REC = {"decided": "split", "proposal_sha256": "x", "carrier": "o/b#1", "flow_test": "tests/test_flow.py", "extra_parts": 0,
       "contracts": [{"name": "export_row", "shape": "export_row(id) -> str", "owner": "o/a#1", "test": "tests/test_row.py", "version": 1}],
       "parts": [{"part": "P1", "key": "o/a#1", "repo": "o/a", "number": 1, "criteria": IDS[:6], "depends_on": [], "state": "open", "cost": 1.5},
                 {"part": "P2", "key": "o/b#1", "repo": "o/b", "number": 1, "criteria": IDS[6:], "depends_on": ["o/a#1"], "state": "open", "cost": 2}]}


def test_the_table_reads_back_each_rows_repository():
    rows = split.parse_table(split.table(REC))
    assert [(r["key"], r["repo"], r["number"], r["depends_on"]) for r in rows] == [("o/a#1", "o/a", 1, []), ("o/b#1", "o/b", 1, ["o/a#1"])]
    # The same format as a record of one repository: the same columns.
    assert split.table(REC).splitlines()[0] == split.HEAD
    one = split.record(split.sample_proposal(11), {"P1": 5, "P2": 6}, "o/a")
    assert set(one["parts"][0]) == set(REC["parts"][0])


def test_the_order_reads_each_part_in_its_own_repository():
    asked = []

    def read(repo, n):
        asked.append((repo, n))
        return {"o/a": "merged", "o/b": "open"}[repo]
    started = []
    io = {"read": read, "busy": lambda repo, n: asked.append(("busy", repo, n)) or False,
          "cost": lambda repo, n: {"o/a": 1.5, "o/b": 2}[repo], "start": lambda key: started.append(key) or True,
          "validate": lambda row, c: True, "close": lambda: None, "create": lambda t, b: 9, "link": lambda n: None}
    rec, _, _ = split.sweep_pass(REC, BODY, io, with_end=False)
    assert ("o/a", 1) in asked and ("o/b", 1) in asked
    assert ("busy", "o/b", 1) in asked
    assert started == ["o/b#1"]
    assert {r["key"]: r["state"] for r in rec["parts"]} == {"o/a#1": "merged", "o/b#1": "started"}
    assert split.cost(rec) == 3.5


def test_the_end_validates_each_row_in_its_own_repository():
    merged = json.loads(json.dumps(REC))
    for r in merged["parts"]:
        r["state"] = "merged"
    seen = []
    action, _ = split.end(merged, IDS, lambda row, c: seen.append((row["repo"], c)) or True)
    assert action == "close"
    assert ("o/a", "C1") in seen and ("o/b", "C11") in seen and ("o/b", "flow") in seen


class FakeReader:
    """depends.py's reader as _validate uses it: every path records the
    repository it was asked in."""

    def __init__(self):
        self.asked = []

    def closing(self, repo, n):
        self.asked.append(("closing", repo, n))
        return [{"number": 7 if repo == "o/a" else 8, "merged": True, "sha": "s" + repo[-1]}]

    def api(self, path, repo=None, *a):
        self.asked.append(("api", repo, path))
        if path.endswith("/pulls/7") or path.endswith("/pulls/8"):
            return {"body": "- [x] **C1** Given …\n  Test: tests/test_one.py\n- [x] **C7** Given …\n  Test: tests/test_seven.py\n"}
        if "check-runs" in path:
            return {"check_runs": [{"status": "completed", "conclusion": "success"}]}
        return {"default_branch": "main"}


def test_validation_on_main_asks_the_rows_repository():
    rd = FakeReader()
    validate = split._validate(rd, "tests/test_flow.py")
    assert validate(REC["parts"][0], "C1") is True
    assert validate(REC["parts"][1], "C7") is True
    repos = {a[1] for a in rd.asked}
    assert repos == {"o/a", "o/b"}
    assert ("api", "o/b", "repos/o/b/contents/tests/test_seven.py?ref=main") in rd.asked
    assert ("api", "o/a", "repos/o/a/commits/sa/check-runs?per_page=100&page=1") in rd.asked


def test_the_parts_state_is_read_through_the_rows_repository(tmp_path):
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps({"repos/o/a": {"private": False}, "repos/o/b": {"private": False},
                              "repos/o/a/issues/1": {"number": 1, "state": "closed", "state_reason": "completed"},
                              "closing o/a#1": [{"number": 7, "merged": True}],
                              "repos/o/b/issues/1": {"number": 1, "state": "open"}}), encoding="utf-8")
    read = split.read_part(split._load("depends_c7", "depends.py").Reader("o/a", str(fx)))
    assert [split.state_of(read, r) for r in REC["parts"]] == ["merged", "open"]


def test_the_board_and_the_parents_wait_name_each_part_by_its_repository():
    receipts = split._load("receipts_c7", "receipts.py")
    text = receipts.board_text(3, True, None, None, state={"split": REC})
    assert "| `o/a` | o/a#1 |" in text and "| `o/b` | o/b#1 |" in text
    ap = split._load("autopilot_c7", "autopilot.py")
    got = ap.next_step({"issue": {"state": "OPEN", "labels": ["accepted"], "type": "Feature"}, "repo": "o/a", "lane": "human-issue",
                        "may_start": [True, "ok"], "seal": "match", "spec": True, "prs": [], "split": REC})
    assert got["who"] == "o/a#1, o/b#1"
