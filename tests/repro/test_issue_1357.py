"""#1357: the engine splits a large PRD into parts, inside one repository.

An accepted Feature with more than `max-criteria` criteria (policy/split.yml),
or whose Spec touches more than `max-modules` modules, is cut by a model into
parts that each ship alone; scripts/split.py checks the cut (code, never the
model), opens each part as a native sub-issue with the parent's criteria by
their own numbers, keeps one record of the parts on the parent's board,
starts each part once every part it depends on merged, and, once all merged,
validates the parent's criteria on `main` before it closes it. GitHub is
stood in by fakes, as in decision.py --test. The script is loaded through a
helper that returns None while it is missing, so each test fails on an
assertion at the base, never on an ImportError."""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/app"
AI = "🤖 AI-generated · Claude Opus 5.5 (Anthropic)"


def load(name, file):
    path = ROOT / "scripts" / file
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def split():
    mod = load("split_1357", "split.py")
    assert mod is not None, "scripts/split.py is missing: nothing splits a large PRD"
    return mod


def prd(n, spec=""):
    crit = "\n".join(f"- C{i}: Given a user of part {i}, when they use it, then thing {i} happens." for i in range(1, n + 1))
    return (f"### Problem\n\nThe app lacks {n} things.\n\n### Scope\n\n- The {n} things.\n\n### Out of scope\n\n- Themes.\n\n"
            f"### Acceptance criteria\n\n{crit}\n\n### Criticality\n\nNormal\n\n{AI}\n" + spec)


def ids_in(body):
    return re.findall(r"(?m)^- (C\d+):", body)


def proposal(groups, deps=None):
    deps = deps or {}
    return {"parts": [{"id": pid, "title": f"Slice {pid}", "slice": f"A user can do the {pid} things.",
                       "criteria": crit, "depends_on": deps.get(pid, [])} for pid, crit in groups.items()]}


class GitHub:
    """The calls split.py makes to open parts and keep the record."""

    def __init__(self, first=40):
        self.next = first
        self.created, self.typed, self.linked, self.saved = [], [], [], []

    def io(self, rows=None):
        def create(title, body):
            self.next += 1
            self.created.append({"n": self.next, "title": title, "body": body})
            return self.next
        return {"rows": lambda: list(rows or []), "create": create, "type": lambda n: self.typed.append(n),
                "link": lambda n: self.linked.append(n), "save": lambda rs: self.saved.append([dict(r) for r in rs])}


ELEVEN = {"A": ["C1", "C2", "C3", "C4"], "B": ["C5", "C6", "C7", "C8"], "C": ["C9", "C10", "C11"]}


def test_c1_eleven_criteria_open_parts_as_sub_issues_with_the_parents_numbers_and_no_pull_request():
    s = split()
    body = prd(11)
    assert s.need(body, "Feature") == "criteria"
    gh = GitHub()
    rows = s.open_parts(REPO, 30, {"title": "feat: eleven things", "body": body}, proposal(ELEVEN, {"B": ["A"]}), gh.io())
    # Every part a native sub-issue, typed Feature, opened with no question.
    assert len(gh.created) == 3 and gh.linked == [c["n"] for c in gh.created] and gh.typed == gh.linked
    # Each criterion in exactly one part, with the parent's number and text.
    seen = [i for c in gh.created for i in ids_in(c["body"])]
    assert sorted(seen, key=lambda i: int(i[1:])) == [f"C{i}" for i in range(1, 12)]
    b = next(c for c in gh.created if "C8:" in c["body"])
    assert "- C8: Given a user of part 8, when they use it, then thing 8 happens." in b["body"]
    assert "C1:" not in b["body"] and "C9:" not in b["body"]
    # Each part's PRD passes the schema as a person's does (no second acceptance needed: the delegated lane).
    schema = load("schema_1357", "issue-schema.py")
    assert all(schema.check(c["body"])["ok"] for c in gh.created)
    # The record: one row per part, by repository and number.
    assert [(r["part"], r["repo"], r["issue"], r["criteria"]) for r in rows] == [
        ("A", REPO, 41, ELEVEN["A"]), ("B", REPO, 42, ELEVEN["B"]), ("C", REPO, 43, ELEVEN["C"])]
    assert gh.saved and gh.saved[-1] == rows
    # No pull request for the parent: next-step waits on its parts, never spec or draft.
    ap = load("autopilot_1357", "autopilot.py")
    for spec in (False, True):
        step = ap.next_step({"issue": {"state": "OPEN", "labels": []}, "lane": "human-issue", "seal": "match", "spec": spec, "parts": rows})
        assert step["action"] == "wait" and step["for"] == "parts", step
    # A run cut half way opens only the parts that are missing.
    gh2 = GitHub(first=50)
    again = s.open_parts(REPO, 30, {"title": "feat: eleven things", "body": body}, proposal(ELEVEN, {"B": ["A"]}), gh2.io(rows[:2]))
    assert [c["n"] for c in gh2.created] == [51] and [r["issue"] for r in again] == [41, 42, 51]


ONE_MODULE = ("### Spec: approach\n\nA new screen.\n\n### Spec: files\n\n- `src/Admin/Screen.php`\n- `src/Admin/Form.php`\n\n"
              "### Spec: tests\n\n" + "\n".join(f"- C{i} → tests/Admin/ScreenTest.php" for i in range(1, 6)) + "\n")


def test_c2_five_criteria_in_one_module_are_coded_whole_as_today():
    s = split()
    assert s.need(prd(5), "Feature") == "" and s.need(prd(5, ONE_MODULE), "Feature") == ""
    assert s.modules_of(prd(5, ONE_MODULE)) == {"src/Admin"}
    # Bugs, Docs, Tasks, sub-issues and decisions are never split, whatever their size.
    assert [s.need(prd(11), t) for t in ("Bug", "Docs", "Task")] == ["", "", ""]
    assert s.need(prd(11), "Feature", sub=True) == ""
    ap = load("autopilot_1357", "autopilot.py")
    base = {"issue": {"state": "OPEN", "labels": []}, "lane": "human-issue", "seal": "match"}
    assert ap.next_step(dict(base, spec=False))["action"] == "spec"
    assert ap.next_step(dict(base, spec=True))["action"] == "draft"
    assert ap.next_step(dict(base, spec=False, parts=[], parts_ready="go"))["action"] == "spec"
    # More than three modules in the Spec, and it is a candidate for a split (the model may find no cut).
    four = ONE_MODULE.replace("- `src/Admin/Form.php`", "- `src/Front/a.php`\n- `scripts/b.py`\n- `docs/c.md`")
    assert s.need(prd(5, four), "Feature") == "modules"
    # The board says nothing of parts for an issue coded whole.
    r = load("receipts_1357", "receipts.py")
    text = r.board_text(7, True, None, None, state={"waits": None})
    assert "Parts" not in text


def test_c3_a_refused_split_opens_nothing_is_asked_again_with_its_reason_twice_then_coded_whole():
    s = split()
    body = prd(11)
    bad = {
        "leaves out a criterion": proposal({"A": ["C1", "C2", "C3", "C4", "C5"], "B": ["C6", "C7", "C8", "C9", "C10"]}),
        "repeats a criterion": proposal({"A": ["C1", "C2", "C3", "C4", "C5", "C6"], "B": ["C6", "C7", "C8", "C9", "C10", "C11"]}),
        "has a cycle": proposal(ELEVEN, {"A": ["C"], "B": ["A"], "C": ["B"]}),
        "names a part that does not exist": proposal(ELEVEN, {"B": ["Z"]}),
    }
    want = {"leaves out a criterion": "C11 is in no part", "repeats a criterion": "C6 is in more than one part",
            "has a cycle": "cycle", "names a part that does not exist": "depends on Z, which is no part"}
    for case, p in bad.items():
        why = s.check(p, body)
        assert why and any(want[case] in w for w in why), (case, why)
        gh = GitHub()
        try:
            s.open_parts(REPO, 30, {"title": "feat: eleven", "body": body}, p, gh.io())
            raise AssertionError(f"{case}: it opened parts")
        except ValueError:
            pass
        assert gh.created == [] and gh.linked == [] and gh.saved == [], case
        # The next try's task carries the reason.
        task = s.task(body, "criteria", refused=[why])
        assert want[case] in task and "slice" in task
    # One part only, or a part over the limit with no reason, is refused too.
    assert any("two parts" in w for w in s.check(proposal({"A": [f"C{i}" for i in range(1, 12)]}), body))
    big = proposal({"A": [f"C{i}" for i in range(1, 10)], "B": ["C10", "C11"]})
    assert any("does not say why" in w for w in s.check(big, body))
    big["parts"][0]["why_larger"] = "One form: its nine fields ship together."
    assert s.check(big, body) == []
    # Tried again at most twice: three refusals, and it is coded whole; never a person.
    lim = s.limits()
    assert lim["tries"] == 2
    assert [s.verdict([["x"]] * n) for n in (1, 2, 3)] == ["retry", "retry", "whole"]
    assert s.verdict([]) == "retry" and s.verdict([[], ["x"]]) == "split"
    # The model's answer is read from its last JSON block; one that does not read is refused, never opened.
    text = 'Here it is:\n```json\n' + __import__("json").dumps(proposal(ELEVEN)) + '\n```\n'
    assert s.check(s.proposal_of(text), body) == []
    assert s.check(s.proposal_of("no json here"), body) != []
    # With more modules than the limit, the model may find no cut whose parts ship alone: coded whole.
    assert s.no_cut({"parts": [], "whole": "one table, one screen"}, "modules") == "one table, one screen"
    assert s.no_cut({"parts": [], "whole": "x"}, "criteria") == ""
