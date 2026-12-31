"""The check of what a Spec says of the code, in autopilot.yml (#2062, P1 of
#1362): the workflow's own steps, run with a stand-in of the CLI, from what
is left of the cap to the row on the issue's board."""
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402
import test_spec_refute as refute  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
WF = "autopilot.yml"
SCRIPT = ROOT / "scripts" / "spec-refute.py"


def jobs():
    assert SCRIPT.is_file(), "the check is scripts/spec-refute.py"
    found = steps.workflow(WF)["jobs"]
    assert "refute" in found, "the job `refute` checks the Spec between `spec` and `draft`"
    return found


def script(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fixture(tmp_path, **state):
    """A board of issue 7 with STATE, on disk: receipts.py's environment."""
    fx = tmp_path / "fixture"
    (fx / "comments").mkdir(parents=True, exist_ok=True)
    env = {"RECEIPTS_FIXTURE": str(fx), "NUMBER": "7", "GITHUB_REPOSITORY": "o/r", "AUTOPILOT_JSON": "null", "HELD": "", "LABELS_JSON": "[]",
           "REPO_AUTONOMY": "", "BODY": "", "PR": ""}
    if state:
        done = subprocess.run([sys.executable, str(ROOT / "scripts/receipts.py"), "state", "set", *(f"{k}={json.dumps(v)}" for k, v in state.items())],
                              env=dict(os.environ, **env), capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stdout + done.stderr
    return env


def board(tmp_path):
    """(the state, the row of the Spec's facts) on issue 7's board."""
    path = tmp_path / "fixture" / "comments" / "7" / "board.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    state, intact = script("receipts").parse_state(text)
    assert intact
    return state, next((l for l in text.splitlines() if l.startswith("| The Spec's facts")), "")


def outbox(tmp_path, *intents):
    path = tmp_path / "work" / ".dx-out-spec" / "outbox.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(i) + "\n" for i in intents), encoding="utf-8")


def check(tmp_path, spec, usd="1", **orders):
    """The steps of `refute` from the author's Spec to its artifact, then
    `draft`'s on the board: {step: Ran}."""
    work = tmp_path / "work"
    outbox(tmp_path, {"kind": "decision", "text": "x"}, {"kind": "spec", "text": spec})
    (work / ".dx-io").mkdir(exist_ok=True)
    (work / ".dx-io" / "g3.json").write_text(json.dumps({"prd": refute.PRD}), encoding="utf-8")
    if not (work / "tree").exists():
        refute.make_tree(work)
    cli = refute.stand_in(tmp_path, **orders)
    env = fixture(tmp_path)
    out = {"take": steps.run(steps.step(WF, "take", "refute"), tmp_path, env=env)}
    out["check"] = steps.run(steps.step(WF, "check", "refute"), tmp_path, env=env, exprs={
        "steps.token.outputs.cli": str(cli), "steps.token.outputs.token": "sk-ant-oat-the-one-token-of-the-job", "github.workspace": str(work),
        "needs.prep.outputs.refute-usd": usd})
    out["board"] = steps.run(steps.step(WF, "The check of its facts, on the board (#2062)", "draft"), tmp_path, env=env,
                             exprs={"needs.prep.outputs.issue": "7"})
    return out


FACTS = refute.spec_of([refute.fact(n, "threats") for n in range(1, 9)], after="", threats="- Spoofing: none.")


# --- C6: the cap ----------------------------------------------------------------

def test_c6_at_the_cap_no_other_agent_starts_and_the_board_names_what_is_left(tmp_path):
    jobs()
    ran = check(tmp_path, FACTS, costs=[0.1, 0.95])
    assert all(r.code == 0 for r in ran.values()), [(k, r.stdout + r.stderr) for k, r in ran.items()]
    assert [c["ids"] for c in refute.calls(tmp_path, "refuter")] == [["FACT-01", "FACT-02", "FACT-03"]]
    assert len(refute.calls(tmp_path)) == 2, "the finder, one refuter, and no third"
    state, row = board(tmp_path)
    assert state["refute_usd"] == 1.05
    assert (state["spec_facts"]["checked"], state["spec_facts"]["confirmed"], state["spec_facts"]["corrected"]) == (3, 3, 0)
    assert state["spec_facts"]["left"] == [{"id": f"FACT-{n:02d}", "why": "not checked: cap"} for n in range(4, 9)]
    assert row.startswith("| The Spec's facts | 3 checked: 3 confirmed, 0 corrected, 0 unverified; ")
    assert all(f"FACT-{n:02d} not checked: cap" in row for n in range(4, 9)) and "FACT-03" not in row


def test_c6_what_a_start_spent_is_taken_off_the_next_ones_cap(tmp_path):
    prep = jobs()["prep"]
    assert prep["outputs"]["refute-usd"].startswith("${{ steps.refute.outputs.refute-usd")
    plan = steps.step(WF, "refute", "prep")

    def left(**state):
        env = fixture(tmp_path, **state)
        ran = steps.run(plan, tmp_path, env=env)
        assert ran.code == 0, ran.stdout + ran.stderr
        return ran.output["refute-usd"]
    assert (left(), left(refute_usd=0.4), left(refute_usd=1.2)) == ("1", "0.6", "0")
    # A repository's own file lowers it.
    mine = tmp_path / "mine.yml"
    mine.write_text("budgets-usd: {spec-refutation: 0.7}\n", encoding="utf-8")
    ran = steps.run(plan, tmp_path, env=dict(fixture(tmp_path, refute_usd=0.4), REPO_AUTONOMY=str(mine)))
    assert ran.output["refute-usd"] == "0.3"
    # A board nobody can read leaves nothing to spend.
    text = tmp_path / "fixture" / "comments" / "7" / "board.md"
    text.write_text(text.read_text(encoding="utf-8").replace('"refute_usd":0.4', '"refute_usd":0.0'), encoding="utf-8")
    assert steps.run(plan, tmp_path, env=fixture(tmp_path)).output["refute-usd"] == "0"


def test_c6_a_start_with_nothing_left_checks_nothing_and_says_so(tmp_path):
    jobs()
    check(tmp_path, FACTS, usd="0")
    assert refute.calls(tmp_path) == []
    _, row = board(tmp_path)
    assert all(f"FACT-{n:02d} not checked: cap" in row for n in range(1, 9))


def test_c6_the_cost_adds_up_over_starts_and_is_in_the_issues_own(tmp_path):
    found = jobs()
    check(tmp_path, FACTS, cost=0.05)
    first = board(tmp_path)[0]["refute_usd"]
    log = tmp_path / "work" / ".dx-out" / "refute.log"
    ap = script("autopilot")
    assert first == 0.2 == ap.run_cost([str(log)]) == json.loads((log.parent / "refute.json").read_text())["usd"]
    assert "4 agents ended, US$ 0.20 in all." in ap.account(ap.read_events(str(log)))
    log.unlink()
    check(tmp_path, FACTS, cost=0.05)
    assert board(tmp_path)[0]["refute_usd"] == 0.4
    assert "refute_usd" in script("receipts").ADDED_KEYS
    end = steps.step(WF, "end", "apply")
    assert "refute" in found["apply"]["needs"] and end["env"]["REFUTE_LOG"] == ".dx-out-refute/refute.log"
    assert any(s.get("with", {}).get("name") == "autopilot-out-refute" and s["with"]["path"] == ".dx-out-refute" for s in found["apply"]["steps"])


# --- it reports, and the Spec goes on as written ----------------------------------

def handed(tmp_path):
    return [json.loads(l) for l in (tmp_path / "work" / ".dx-out" / "outbox.jsonl").read_text(encoding="utf-8").splitlines()]


def test_the_spec_goes_on_as_written_whatever_the_check_finds_or_fails(tmp_path):
    found = jobs()
    ran = check(tmp_path / "false", FACTS, answers={"FACT-02": {"answer": "false", "why": "it | does @not"}, "FACT-03": {"quote": "none of it"}})
    assert ran["take"].output == {"took": "true"} and handed(tmp_path / "false") == [{"kind": "spec", "text": FACTS}]
    state, row = board(tmp_path / "false")
    assert (state["spec_facts"]["checked"], state["spec_facts"]["confirmed"], state["spec_facts"]["unverified"]) == (8, 6, 1)
    assert "FACT-02 false: it / does ＠not" in row and "FACT-03 not verifiable: " in row
    # A script that dies: the Spec as written, the items as not checked.
    dead = tmp_path / "dead"
    ran = check(dead, FACTS, usd="not a number")
    assert ran["check"].code != 0 and handed(dead) == [{"kind": "spec", "text": FACTS}]
    assert "FACT-01 not checked: no answer" in board(dead)[1]
    by_id = {s.get("id"): s for s in found["refute"]["steps"]}
    assert all(by_id[k].get("continue-on-error") is True for k in ("tree", "token", "check"))
    upload = found["refute"]["steps"][-1]
    assert upload["if"].startswith("always()") and upload["with"]["name"] == "autopilot-out-refute" and upload["with"]["path"] == ".dx-out"


def test_an_outbox_with_a_stop_or_no_spec_is_left_as_it_is(tmp_path):
    jobs()
    spec, stop = {"kind": "spec", "text": FACTS}, {"kind": "stop", "text": "why"}
    for n, intents in enumerate(([spec, stop], [stop], [], [{"kind": "decision", "text": "x"}], [spec, spec])):
        at = tmp_path / str(n)
        outbox(at, *intents)
        ran = steps.run(steps.step(WF, "take", "refute"), at)
        assert (ran.code, ran.output) == (0, {"took": "false"}), ran.stderr
        assert not (at / "work" / ".dx-out").exists()


def downloads(job, ctx):
    """The artifacts JOB downloads in CTX, by their steps' `if:`."""
    names = []
    for s in jobs()[job]["steps"]:
        if "download-artifact" in str(s.get("uses", "")) and steps.evaluate(str(s.get("if", "'x' == 'x'")), ctx):
            names.append(s["with"]["name"])
    return names


def test_the_draft_applies_one_outbox_and_none_of_a_lost_job(tmp_path):
    need = lambda result, took="": {"needs.refute.result": result, "needs.refute.outputs.took": took}
    assert downloads("draft", need("success", "true")) == ["autopilot-out-refute"]
    assert downloads("draft", need("success", "false")) == ["autopilot-out-spec"]
    assert downloads("draft", need("skipped")) == ["autopilot-out-spec"]
    assert downloads("draft", need("failure", "true")) == downloads("draft", need("failure")) == []
    draft = steps.step(WF, "draft", "draft")
    assert "needs.refute.result != 'success'" in draft["env"]["REFUTE_LOST"]
    ran = steps.run(draft, tmp_path, env={"REFUTE_LOST": "true"}, stubs={"gh": "exit 9"})
    assert ran.code == 0 and "the Spec's facts" in ran.output["why"] and ran.calls == []
    ap = script("autopilot")
    assert ap.lost_jobs({"SPEC_RESULT": "success", "SPEC_AGENT": "success", "REFUTE_RESULT": "failure"}) == ["refute"]
    assert jobs()["refute"]["name"].endswith(ap.LOST_JOBS["refute"])
    assert steps.step(WF, "end", "apply")["env"]["REFUTE_RESULT"] == "${{ needs.refute.result }}"


def test_the_job_reads_the_specs_commit_and_holds_one_token(tmp_path):
    found = jobs()
    job = found["refute"]
    assert job["permissions"] == {"contents": "read"} and "create-github-app-token" not in json.dumps(job)
    assert found["spec"]["outputs"]["commit"] == "${{ steps.tree.outputs.commit }}"
    token = steps.step(WF, "token", "refute")
    assert token["with"]["keep-cli"] == "true" and token["with"]["model"] == refute.load().MODEL
    # The commit named, of a branch that has moved since.
    server = tmp_path / "server" / "o" / "r"
    server.parent.mkdir(parents=True)
    made = refute.make_tree(tmp_path / "made")
    git = lambda *a: subprocess.run(["git", "-C", str(made), *a], check=True, capture_output=True, text=True).stdout.strip()
    sha = git("rev-parse", "HEAD")
    refute.git(made, "commit", "-aqm", "two")
    subprocess.run(["git", "clone", "-q", str(made), str(server)], check=True)
    subprocess.run(["git", "-C", str(server), "config", "uploadpack.allowAnySHA1InWant", "true"], check=True)
    ran = steps.run(steps.step(WF, "tree", "refute"), tmp_path, env={"COMMIT": sha, "TOKEN": "t", "REPRO_TEST": "src/link.py", "GITHUB_SERVER_URL": f"file://{tmp_path}/server"})
    tree = tmp_path / "work" / "tree"
    assert ran.code == 0, ran.stderr
    assert (tree / "src" / "a.py").read_text(encoding="utf-8").startswith("alpha") and not (tree / "src" / "link.py").is_symlink()
    assert "AUTHORIZATION" not in (tree / ".git" / "config").read_text(encoding="utf-8")
