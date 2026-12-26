"""#1421 C4: the engine's change that widens a permission its accepted
issue does not ask for does not merge, and the widening goes back to the
autopilot by name: G7 refuses "widening not asked: <name>", a fix round
of the kind `widening` whose note names it. The second review says what
the change widens and whether the issue asks for it (`widens`, `asked`),
and its brief carries the asks computed from git, never the first
review's answer."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1421_c4", "autonomy.py")
ap = load("autopilot_1421_c4", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "4" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = (ROOT / "tests/workflows/test_engine_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
WF = ".github/workflows/waiting-update.yml"
FILES = sorted([WF, "scripts/waiting.py", TEST])
WIDENS = f"{WF}: job update gets contents: write it did not have"


def asks():
    return autonomy.engine_asks(HERE, FILES, [WIDENS])


def decide(rec):
    return ap.decide(HERE, SPEC, "high", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[WIDENS],
                     head_sha=HEAD, review_reasons=[], second_review=rec)


def record(answers, widens=()):
    answer = {"blocking": False, "summary": "read it", "proves": {"access": False, "no-way-back": False},
              "tests": {"access": [], "no-way-back": []}, "widens": list(widens),
              "asked": [{"ask": a, "answer": answers.get(a, "no")} for a in asks()]}
    return ap.second_record(answer, HEAD)


def test_c4_the_record_keeps_what_it_widens_and_whether_it_was_asked():
    rec = record({f"Widens: {WIDENS}": "no"}, widens=["contents: write for the update job"])
    assert rec["widens"] == ["contents: write for the update job"], rec
    assert rec["asked"].get(f"Widens: {WIDENS}") == "no", rec
    odd = ap.second_record({"blocking": False, "asked": [{"ask": "x", "answer": "maybe"}, "y"], "widens": "z"}, HEAD)
    assert odd["asked"] == {} and odd["widens"] == [], odd


def test_c4_a_widening_not_asked_does_not_merge_and_is_named():
    for said in ("no", "unsure"):
        ok, why = decide(record({a: "yes" for a in asks()} | {f"Widens: {WIDENS}": said}))
        assert not ok, why
        assert why.startswith("widening not asked: ") and WIDENS in why, why
        assert "a person" not in why, why


def test_c4_a_widening_the_record_does_not_name_is_not_asked():
    rec = record({a: "yes" for a in asks()})
    rec["asked"].pop(f"Widens: {WIDENS}")
    ok, why = decide(rec)
    assert not ok and WIDENS in why, why


def test_c4_its_own_reading_of_a_widening_counts_too():
    ok, why = decide(record({a: "yes" for a in asks()}, widens=["a secret passed to a step"]))
    assert not ok and "a secret passed to a step" in why, why


def test_c4_asked_by_the_issue_it_merges():
    ok, why = decide(record({a: "yes" for a in asks()}))
    assert ok, why


def test_c4_it_goes_back_to_the_autopilot_by_name(monkeypatch):
    ok, why = decide(record({}))
    assert ap.fixable_refusal(why) == "widening", why
    wrote = {}
    monkeypatch.setattr(ap, "gh", lambda *a, **k: None)
    monkeypatch.setattr(ap, "set_board", lambda repo, pr, kind, **kw: wrote.update(kw))
    assert ap.refusal_fix_apply("DiluxOne/.github", 9, HEAD, why, {"rounds": 0}, 8, ["accepted"], cap=3) == "asked"
    assert wrote["refusal_fix_kind"] == "widening" and WIDENS in wrote["refusal_fix_why"], wrote
    note = ap.refusal_note({"kind": "widening", "why": wrote["refusal_fix_why"]})
    assert WIDENS in note and "a person" not in note, note


def test_c4_the_brief_carries_the_asks_and_the_new_keys(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *a: subprocess.run(a, cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    run("git", "init", "-q")
    run("git", "config", "user.email", "t@t")
    run("git", "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "base", "--no-gpg-sign")
    (repo / "a.txt").write_text("b\n")
    run("git", "commit", "-qam", "head", "--no-gpg-sign")
    (tmp_path / "asks").write_text("\n".join(asks()) + "\n")
    env = dict(os.environ, REPO="DiluxOne/.github", PR="9", BASE=run("git", "rev-parse", "HEAD~1"), HEAD=run("git", "rev-parse", "HEAD"),
               ISSUE_BODY=str(tmp_path / "none"), OUT=str(tmp_path / "brief.md"), ASKS=str(tmp_path / "asks"))
    subprocess.run(["bash", str(ROOT / "scripts/second-review-brief.sh")], cwd=repo, env=env, check=True)
    brief = (tmp_path / "brief.md").read_text()
    assert f"Widens: {WIDENS}" in brief and "`widens`" in brief and "`asked`" in brief, brief[:2000]


def test_c4_the_answer_schema_has_the_keys():
    import shlex
    import yaml
    wf = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))
    s = next(st for st in wf["jobs"]["second-review"]["steps"] if st.get("id") == "second-model")
    args = shlex.split(s["with"]["claude_args"])
    schema = json.loads(args[args.index("--json-schema") + 1])
    assert {"widens", "asked"} <= set(schema["required"]), schema["required"]
    answer = schema["properties"]["asked"]["items"]["properties"]["answer"]
    assert answer["enum"] == ["yes", "no", "unsure"], answer


def test_c4_an_ask_longer_than_300_characters_can_be_answered_yes():
    # #1434's review: second_record cuts each ask at 300 characters, and
    # engine_refusal compared the whole ask with it, so a long one never
    # matched. Both sides are cut the same way.
    long_ask = "Widens: " + WF + ": job update gets " + "x" * 400
    answer = {"blocking": False, "summary": "read it", "proves": {}, "tests": {}, "widens": [],
              "asked": [{"ask": long_ask, "answer": "yes"}]}
    rec = ap.second_record(answer, HEAD)
    assert ap.engine_refusal([long_ask], rec, HEAD) == "", rec
    answer["asked"][0]["answer"] = "no"
    assert ap.engine_refusal([long_ask], ap.second_record(answer, HEAD), HEAD).startswith(ap.WIDENING_NOT_ASKED)
