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


def record(repo_of=lambda part: REPO):
    return [{"part": "A", "repo": repo_of("A"), "issue": 41, "criteria": ["C1", "C2", "C3", "C4"], "depends_on": [], "state": "waiting"},
            {"part": "B", "repo": repo_of("B"), "issue": 42, "criteria": ["C5", "C6", "C7", "C8"], "depends_on": ["A"], "state": "waiting"},
            {"part": "C", "repo": repo_of("C"), "issue": 43, "criteria": ["C9", "C10", "C11"], "depends_on": [], "state": "waiting"}]


class Parts:
    """GitHub as the order reads it: each part's state, asked by (repo, number)."""

    def __init__(self, rows, states, fail=()):
        self.rows, self.states, self.fail = rows, dict(states), set(fail)
        self.asked, self.started, self.saved, self.ended = [], [], [], []

    def state(self, repo, n):
        self.asked.append((repo, n))
        if (repo, n) in self.fail:
            raise RuntimeError("HTTP 502: GitHub did not answer")
        return self.states[(repo, n)]

    def io(self):
        return {"rows": lambda: [dict(r) for r in self.rows], "state": self.state, "busy": lambda repo, n: False,
                "start": lambda repo, n: self.started.append((repo, n)),
                "save": lambda rows: (self.saved.append([dict(r) for r in rows]), setattr(self, "rows", [dict(r) for r in rows])),
                "end": lambda rows: self.ended.append(rows)}


def test_c4_a_part_starts_once_every_part_it_depends_on_merged_and_one_with_none_at_once():
    s = split()
    gh = Parts(record(), {(REPO, 41): "open", (REPO, 42): "open", (REPO, 43): "open"})
    # B waits while A is open; A and C depend on none: they go at once.
    assert s.ready(gh.rows, REPO, 42, gh.state) == "wait"
    assert s.ready(gh.rows, REPO, 41, gh.state) == "go" and s.ready(gh.rows, REPO, 43, gh.state) == "go"
    assert s.ready(gh.rows, REPO, 99, gh.state) == "", "an issue that is no part of the record is not held"
    # A closed unmerged is no merge: B still waits.
    gh.states[(REPO, 41)] = "closed"
    assert s.ready(gh.rows, REPO, 42, gh.state) == "wait"
    # A pass while A is open starts the parts that depend on none, never B.
    gh.states[(REPO, 41)] = "open"
    s.advance(REPO, 30, gh.io())
    assert (REPO, 42) not in gh.started and {(REPO, 41), (REPO, 43)} <= set(gh.started)
    assert {r["part"]: r["state"] for r in gh.rows} == {"A": "started", "B": "waiting", "C": "started"}
    # A's pull request merged (its issue closed by it): the next pass starts B, with no person's step.
    gh.started.clear()
    gh.states[(REPO, 41)] = "merged"
    assert s.ready(gh.rows, REPO, 42, gh.state) == "go"
    s.advance(REPO, 30, gh.io())
    assert gh.started == [(REPO, 42)]
    assert {r["part"]: r["state"] for r in gh.rows} == {"A": "merged", "B": "started", "C": "started"}
    # A part started already, or whose run is in progress, is not started twice.
    gh.started.clear()
    s.advance(REPO, 30, gh.io())
    assert gh.started == []
    # next-step, from a part's readiness: it waits, never a person's step, and starts once it is `go`.
    ap = load("autopilot_1357", "autopilot.py")
    base = {"issue": {"state": "OPEN", "labels": []}, "lane": "delegated", "seal": "match", "spec": False}
    w = ap.next_step(dict(base, parts_ready="wait"))
    assert (w["action"], w["for"]) == ("wait", "parts") and w["for"] not in ap.PERSON_DECISIONS and "parts" in ap.BOT_WAITS
    assert ap.next_step(dict(base, parts_ready="go"))["action"] == "spec"
    # The engine starts it as the sweep does: the bot's continue on the part, from issues.yml and the hourly sweep.
    yaml = __import__("yaml")
    # A part's pull request merging into main asks the sweep (issues.yml, and every repository's caller).
    for caller in (".github/workflows/issues.yml", "workflow-templates/issues.yml"):
        cond = yaml.safe_load((ROOT / caller).read_text(encoding="utf-8"))["jobs"]["autopilot-sweep"]["if"]
        assert "github.event.pull_request.merged == true" in cond, caller
    sweep = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))
    assert any("split.py sweep" in (st.get("run") or "") for st in sweep["jobs"]["sweep"]["steps"])
    wf = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))
    need = next(st for st in wf["jobs"]["split"]["steps"] if st.get("id") == "need")["run"]
    assert "split.py ready" in need and "split=wait" in need


def test_c5_a_state_github_does_not_give_is_unknown_nothing_after_it_starts_and_it_is_asked_again():
    s = split()
    rows = record()
    rows[0]["state"] = rows[2]["state"] = "started"
    gh = Parts(rows, {(REPO, 41): "merged", (REPO, 42): "open", (REPO, 43): "open"}, fail={(REPO, 41)})
    # A's state cannot be read: B's order is unknown, never go and never wait.
    assert s.ready(gh.rows, REPO, 42, gh.state) == "unknown"
    s.advance(REPO, 30, gh.io())
    assert gh.started == [], "nothing that depends on an unknown state starts"
    stored = {r["part"]: r["state"] for r in gh.rows}
    assert stored["A"] == "unknown" and stored["A"] not in ("merged", "closed") and stored["B"] == "waiting"
    assert gh.ended == [], "an unknown part is not taken as merged: the parent does not end"
    # next-step, from `unknown`: it waits, and says it asks again.
    ap = load("autopilot_1357", "autopilot.py")
    step = ap.next_step({"issue": {"state": "OPEN", "labels": []}, "lane": "delegated", "seal": "match", "spec": False, "parts_ready": "unknown"})
    assert (step["action"], step["for"]) == ("wait", "parts") and "again" in step["why"]
    # The next pass asks GitHub again; once it answers merged, B starts.
    asked = gh.asked.count((REPO, 41))
    gh.fail.clear()
    s.advance(REPO, 30, gh.io())
    assert gh.asked.count((REPO, 41)) > asked
    assert gh.started == [(REPO, 42)] and {r["part"]: r["state"] for r in gh.rows}["A"] == "merged"
    # A part GitHub cannot answer for is not started either.
    gh2 = Parts(record(), {(REPO, 41): "open", (REPO, 42): "open", (REPO, 43): "open"}, fail={(REPO, 43)})
    s.advance(REPO, 30, gh2.io())
    assert (REPO, 43) not in gh2.started and (REPO, 41) in gh2.started


def part_spec(criteria, test):
    return "\n### Spec: tests\n\n" + "\n".join(f"- {c} → {test}" for c in criteria) + "\n"


class Main:
    """GitHub at the end: the parts' issues (with their Specs), main's G6, and what the end does."""

    def __init__(self, rows, unmet=()):
        self.rows, self.unmet_ids = rows, list(unmet)
        self.bodies = {(r["repo"], r["issue"]): prd(11) + part_spec(r["criteria"], f"tests/test_part_{r['part'].lower()}.py") for r in rows}
        self.checked, self.closed, self.asked, self.saved = [], [], [], []
        self.gh = GitHub(first=60)

    def io(self):
        def unmet(body):
            self.checked.append(body)
            return [(c, f"no test at the head for {c}") for c in self.unmet_ids]
        io = self.gh.io(self.rows)
        io.update({"body": lambda repo, n: self.bodies[(repo, n)], "unmet": unmet, "close": lambda text: self.closed.append(text),
                   "ask": lambda text: self.asked.append(text), "save": lambda rows, extra: self.saved.append(([dict(r) for r in rows], extra))})
        return io


def test_c6_every_part_merged_validates_the_parent_on_main_and_closes_it_only_when_all_are_met():
    s = split()
    parent = {"title": "feat: eleven things", "body": prd(11)}
    merged = [dict(r, state="merged") for r in record()]
    # All met: the parent closes as completed, after G6 checked every criterion, each with its part's test.
    m = Main(merged)
    assert s.end(REPO, 30, parent, merged, 0, m.io()) == "closed"
    assert len(m.closed) == 1 and m.gh.created == [] and m.asked == []
    checked = m.checked[-1]
    assert sorted(re.findall(r"(?m)^- (C\d+):", checked), key=lambda i: int(i[1:])) == [f"C{i}" for i in range(1, 12)]
    assert "- C9 → tests/test_part_c.py" in checked and "- C1 → tests/test_part_a.py" in checked
    # C9 unmet on main: no close; one more part opens with C9 alone, by its own number, counted.
    m = Main(merged, unmet=["C9"])
    assert s.end(REPO, 30, parent, merged, 0, m.io()) == "extra"
    assert m.closed == [] and len(m.gh.created) == 1 and ids_in(m.gh.created[0]["body"]) == ["C9"]
    assert m.gh.linked == [61] and m.gh.typed == [61]
    rows, extra = m.saved[-1]
    assert extra == 1 and rows[-1]["criteria"] == ["C9"] and rows[-1]["issue"] == 61 and rows[-1]["part"] not in ("A", "B", "C")
    # After `extra-parts` (2) more parts, a person is asked; nothing else opens and it stays open.
    m = Main(merged, unmet=["C9"])
    assert s.end(REPO, 30, parent, merged, s.limits()["extra-parts"], m.io()) == "asked"
    assert m.closed == [] and m.gh.created == [] and len(m.asked) == 1 and "C9" in m.asked[0]
    # The end runs only once every part merged: advance calls it then, never before.
    gh = Parts([dict(r, state="started") for r in record()], {(REPO, 41): "merged", (REPO, 42): "merged", (REPO, 43): "open"})
    s.advance(REPO, 30, gh.io())
    assert gh.ended == []
    gh.states[(REPO, 43)] = "merged"
    s.advance(REPO, 30, gh.io())
    assert len(gh.ended) == 1


def test_c7_a_record_of_two_repositories_is_answered_by_each_rows_repository_with_no_change_of_format():
    s = split()
    two = record(lambda part: "O/b" if part == "B" else "O/a")
    gh = Parts(two, {("O/a", 41): "merged", ("O/b", 42): "open", ("O/a", 43): "open"})
    # Each row is matched and asked by its own repository and number, never by text.
    assert s.ready(two, "O/b", 42, gh.state) == "go"
    assert s.ready(two, "O/a", 42, gh.state) == "", "O/a#42 is no part: the repository is part of the match"
    assert ("O/a", 41) in gh.asked and all(r in ("O/a", "O/b") for r, _ in gh.asked)
    gh.asked.clear()
    assert [(r["repo"], r["issue"]) for r in s.next_parts(two, gh.state)] == [("O/b", 42), ("O/a", 43)]
    assert set(gh.asked) <= {("O/a", 41), ("O/b", 42), ("O/a", 43)} and ("O/b", 42) in gh.asked
    s.advance("O/a", 30, gh.io())
    assert set(gh.started) == {("O/b", 42), ("O/a", 43)}
    # A dependency in another repository: B depends on A of O/a, and waits while O/a#41 is open.
    gh2 = Parts(two, {("O/a", 41): "open", ("O/b", 42): "open", ("O/a", 43): "open"})
    assert s.ready(two, "O/b", 42, gh2.state) == "wait"
    # The board's one Parts table renders each row's repository, and parses back to the same rows.
    r = load("receipts_1357", "receipts.py")
    table = r.parts_table(two)
    assert "| Part | Repository | Sub-issue | Criteria | Depends on | State |" in table
    assert "| B | O/b | [#42](https://github.com/O/b/issues/42) | C5, C6, C7, C8 | A | waiting |" in table
    assert r.parse_parts(table) == [{k: v for k, v in row.items()} for row in two]
    board = r.board_text(30, True, None, None, state={"parts": two})
    assert board.count("| Part | Repository |") == 1 and r.parse_parts(board) == two
    # The record a board holds is the same format, whatever the repositories (C1's rows are one repository).
    assert r.parse_parts(r.parts_table(record())) == record()
