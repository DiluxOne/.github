#!/usr/bin/env python3
"""The merge verdict (#1529): what dilux-gate publishes as the check
`Merge verdict` on a pull request's head or a merge group's commit.

merge-verdict.yml runs it on `workflow_run`, from main, in the environment
`engine-merge`. It decides from the gates' results alone: the checks main's
rulesets require (GET /repos/{repo}/rules/branches/main) as they ended on
that commit (GET /repos/{repo}/commits/{sha}/check-runs). A required check
counts only from the App the ruleset names for it (`integration_id`), when
it names one; its latest run decides. A check named `Merge verdict` is the
verdict itself, never one of its gates: a pull request's own job that
creates one decides nothing here, nor in main's ruleset, which requires it
from dilux-gate's App.

  success      every other required check ended success, neutral or skipped
  failure      one of them ended otherwise, or the rulesets require nothing
               else to decide on (fails closed)
  in_progress  one of them has not ended yet, or has not reported

On the autopilot's pull request of this repository that touches a control
or widens (#1421 C6), the verdict also carries the engine's rule, from
main: merge-verdict.yml runs scripts/autopilot.py engine-verdict (and the
second review, at the end of "Pull request engine") once the gates passed,
and `engine` lays its state over the gates' verdict (with_engine). No
second verdict, App or environment: this check is the one main requires.

  merge-verdict.py decide RULES CHECKS
                     {status, conclusion, title, summary} (JSON): RULES is
                     the branch's rules (a JSON list), CHECKS the commit's
                     check runs (a JSON list, or {check_runs: [...]}, or a
                     list of such pages)
  merge-verdict.py engine VERDICT
                     the verdict of VERDICT (decide's JSON) with the
                     engine's rule: STATE and WHY (engine-verdict's, or a
                     merge group's carried one), ENGINE_RUN (`true` in
                     the run where the second review runs) and SECOND
                     (#1759: a file, the whole record it decided with)
  merge-verdict.py --test   self-test
"""
import json
import os
import sys

VERDICT = "Merge verdict"
PASSED = {"success", "neutral", "skipped"}


def required(rules):
    """The required checks of RULES, but the verdict: (context, app id or
    None), each once, in order. Pure."""
    seen, out = set(), []
    for r in rules or []:
        if not isinstance(r, dict) or r.get("type") != "required_status_checks":
            continue
        for c in (r.get("parameters") or {}).get("required_status_checks") or []:
            name = c.get("context") if isinstance(c, dict) else None
            if not name or name == VERDICT:
                continue
            key = (name, c.get("integration_id"))
            if key not in seen:
                seen.add(key)
                out.append(key)
    return out


def runs_of(checks):
    """The check runs, flat, whatever page shape the API gave. Pure."""
    if isinstance(checks, dict):
        return list(checks.get("check_runs") or [])
    out = []
    for c in checks or []:
        if isinstance(c, dict) and "check_runs" in c:
            out.extend(c.get("check_runs") or [])
        elif isinstance(c, dict):
            out.append(c)
    return out


def decide(rules, checks):
    """The verdict, from the required checks and the commit's runs. Pure."""
    want = required(rules)
    runs = runs_of(checks)
    if not want:
        return {"status": "completed", "conclusion": "failure", "title": "Nothing to decide on",
                "summary": "main's rulesets require no check but the verdict: it fails closed."}
    failed, waiting, passed = [], [], []
    for name, app in want:
        mine = [r for r in runs if r.get("name") == name and (app is None or (r.get("app") or {}).get("id") == app)]
        last = max(mine, key=lambda r: r.get("id") or 0) if mine else None
        if last is None or last.get("status") != "completed":
            waiting.append(name)
        elif last.get("conclusion") in PASSED:
            passed.append(name)
        else:
            failed.append(f"{name} ({last.get('conclusion')})")
    lines = [f"- failed: {n}" for n in failed] + [f"- waiting: {n}" for n in waiting] + [f"- passed: {n}" for n in passed]
    summary = "\n".join(lines)
    if failed:
        return {"status": "completed", "conclusion": "failure", "title": f"{len(failed)} required check(s) failed", "summary": summary}
    if waiting:
        return {"status": "in_progress", "conclusion": None, "title": f"Waiting on {len(waiting)} required check(s)", "summary": summary}
    return {"status": "completed", "conclusion": "success", "title": "Every required check passed", "summary": summary}


def with_engine(verdict, state, why, engine_run, second=""):
    """#1421 C6: VERDICT (decide's) with the engine's rule laid over it.
    The gates decide first: a verdict that did not pass stays as it is.
    STATE "" or "skip" (nothing of the engine's to say) leaves it; "success"
    keeps it, saying why; "failure" fails it with WHY; "review" (only the
    second review is missing) waits for the engine's run (ENGINE_RUN false),
    and in that run, where the second review ran and gave no answer, fails
    (its next run asks again); anything else fails closed. SECOND
    (#1759 C2): the whole text of the second review's record the engine's
    rule decided with (scripts/second-review.py publish), carried whole
    in the summary of a verdict it decides, so the head's record is the
    one published. Pure."""
    verdict = dict(verdict or {})
    if verdict.get("status") != "completed" or verdict.get("conclusion") != "success":
        return verdict
    state, why = str(state or "").strip(), str(why or "").strip()
    gates = str(verdict.get("summary") or "")
    if state in ("", "skip"):
        return verdict
    second = str(second or "").strip()
    tail = f"\n\n{second}" if second else ""
    if state == "success":
        return dict(verdict, summary=f"{gates}\n- engine's rule: {why}".strip() + tail)
    if state == "review" and not engine_run:
        return {"status": "in_progress", "conclusion": None, "title": "Waiting on the second review",
                "summary": f"{why}\n\n{gates}".strip()}
    if state == "review":
        why = f"the second review gave no answer at this head: the engine's next run asks again ({why})"
    elif state != "failure":
        why = f"no verdict could be reached: {why or 'nothing was decided'}"
    return {"status": "completed", "conclusion": "failure", "title": "The engine's rule refuses it",
            "summary": f"{why}\n\n{gates}".strip() + tail}


def self_test():
    ok = True

    def check(label, got, want):
        nonlocal ok
        if got != want:
            ok = False
            print(f"FAIL {label}: {got!r} != {want!r}")

    def rule(*cs):
        return [{"type": "required_status_checks", "parameters": {"required_status_checks": list(cs)}}]

    def run(name, conclusion="success", app=15368, rid=1, status="completed"):
        return {"id": rid, "name": name, "status": status, "conclusion": conclusion, "app": {"id": app}}

    s = {"context": "Scripts (self-tests)"}
    v = {"context": VERDICT, "integration_id": 6345823}
    check("all passed", decide(rule(s, v), [run("Scripts (self-tests)")])["conclusion"], "success")
    check("skipped passes", decide(rule(s), [run("Scripts (self-tests)", "skipped")])["conclusion"], "success")
    check("one failed", decide(rule(s), [run("Scripts (self-tests)", "failure")])["conclusion"], "failure")
    check("missing waits", decide(rule(s), [])["status"], "in_progress")
    check("running waits", decide(rule(s), [run("Scripts (self-tests)", None, status="in_progress")])["status"], "in_progress")
    check("latest run decides", decide(rule(s), [run("Scripts (self-tests)", "failure", rid=1), run("Scripts (self-tests)", rid=2)])["conclusion"], "success")
    check("a forged verdict is no gate", decide(rule(v), [run(VERDICT)])["conclusion"], "failure")
    check("wrong app does not count", decide(rule({**s, "integration_id": 15368}), [run("Scripts (self-tests)", app=7)])["status"], "in_progress")
    check("pages", runs_of([{"check_runs": [run("a")]}, {"check_runs": [run("b")]}]), [run("a"), run("b")])
    check("one page", runs_of({"check_runs": [run("a")]}), [run("a")])
    check("required once", required(rule(s, s, v) + [{"type": "deletion"}]), [("Scripts (self-tests)", None)])
    green = decide(rule(s), [run("Scripts (self-tests)")])
    red = decide(rule(s), [run("Scripts (self-tests)", "failure")])
    check("engine: the gates decide first", with_engine(red, "success", "x", True), red)
    check("engine: nothing to say", [with_engine(green, "", "", False), with_engine(green, "skip", "x", True)], [green, green])
    check("engine: success keeps it", with_engine(green, "success", "asked", True)["conclusion"], "success")
    check("engine: failure fails", with_engine(green, "failure", "widening not asked: Widens: a", False)["conclusion"], "failure")
    check("engine: review waits outside the engine's run", with_engine(green, "review", "x", False)["status"], "in_progress")
    check("engine: review with no answer fails in it", with_engine(green, "review", "x", True)["conclusion"], "failure")
    check("engine: unknown fails closed", with_engine(green, "weird", "", False)["conclusion"], "failure")
    rec = "### Second review at abc1234 · blocks\n\nthe whole reason\n<!-- dx-second-review-record {} -->"
    check("#1759 engine: the record goes out whole", [rec in with_engine(green, st, "x", True, rec)["summary"] for st in ("success", "failure")], [True, True])
    check("#1759 engine: no record, the summary as before", with_engine(green, "success", "asked", True, ""), with_engine(green, "success", "asked", True))
    print("merge-verdict.py: all tests passed" if ok else "merge-verdict.py: FAILED")
    return 0 if ok else 1


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    if len(argv) == 3 and argv[0] == "decide":
        with open(argv[1], encoding="utf-8") as f:
            rules = json.load(f)
        with open(argv[2], encoding="utf-8") as f:
            checks = json.load(f)
        print(json.dumps(decide(rules, checks)))
        return 0
    if len(argv) == 2 and argv[0] == "engine":
        with open(argv[1], encoding="utf-8") as f:
            verdict = json.load(f)
        second = ""
        path = os.environ.get("SECOND", "")
        if path and os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                second = f.read()
        print(json.dumps(with_engine(verdict, os.environ.get("STATE", ""), os.environ.get("WHY", ""),
                                     os.environ.get("ENGINE_RUN", "") == "true", second)))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
