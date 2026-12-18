"""#1200: the whole engine shares one App budget. A burst of the drift
check stopped every repository's flow for up to an hour, and a rate-limit
answer was mistaken for a permission one. Each test is one criterion."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import evaluate, run as steps_run  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SYNC = ROOT / "scripts" / "sync-repos.py"
FLOWS = ROOT / ".github" / "workflows"


def outputs(path):
    return dict(l.split("=", 1) for l in path.read_text().splitlines() if "=" in l) if path.exists() else {}


def guard(tmp_path, *extra):
    out = tmp_path / "output"
    out.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update({"GITHUB_OUTPUT": str(out), "PATH": f"{tmp_path / 'nogh'}:{os.environ['PATH']}"})
    ran = subprocess.run([sys.executable, str(SYNC), "guard", "--file", str(tmp_path / "last-run"), *extra],
                         capture_output=True, text=True, env=env, timeout=60)
    return ran, outputs(out)


def test_c1_drift_twice_within_an_hour_writes_nothing(tmp_path):
    # No gh at all: the guard never calls the API, read or write.
    nogh = tmp_path / "nogh"
    nogh.mkdir()
    (nogh / "gh").write_text("#!/bin/sh\necho \"gh $*\" >> \"$(dirname \"$0\")/calls\"\nexit 1\n")
    (nogh / "gh").chmod(0o755)

    # The first run: no run before it, it goes, and it stamps its end.
    ran, out = guard(tmp_path)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert out.get("go") == "true"
    ran, _ = guard(tmp_path, "--stamp")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    finished = int((tmp_path / "last-run").read_text().strip())
    assert abs(finished - time.time()) < 60

    # Dispatched again within the hour: it does not go, and says when it may.
    ran, out = guard(tmp_path)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert out.get("go") == "false"
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(finished + 3600))
    assert out.get("next") == when
    assert f"the next may run from {when}" in ran.stdout
    assert not (nogh / "calls").exists(), "the guard called the API"
    # The daily schedule is never skipped (#1205): only a dispatched run
    # waits for the hour, so a dispatch just before it costs no day's run.
    ran, out = guard(tmp_path, "--event", "schedule")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert out.get("go") == "true"
    _, out = guard(tmp_path, "--event", "workflow_dispatch")
    assert out.get("go") == "false"

    # An hour after the last one finished, it goes again: it only delays.
    (tmp_path / "last-run").write_text(str(int(time.time()) - 3601))
    _, out = guard(tmp_path)
    assert out.get("go") == "true"
    # A guard file that is not a time never stops the sync.
    (tmp_path / "last-run").write_text("soon")
    _, out = guard(tmp_path)
    assert out.get("go") == "true"

    # The workflow, run as the runner does: the stamp of one run stops the
    # next within the hour, and then no step that reads or writes through
    # the API runs; the end is kept in the cache for the next run.
    wf = yaml.safe_load((FLOWS / "org-drift.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["drift"]["steps"]
    where = {x.get("id"): i for i, x in enumerate(steps) if x.get("id")}
    assert "guard" in where, "org-drift.yml has no hourly guard"
    at, stamp = where["guard"], where["stamp"]
    restore, save = steps[at - 1], steps[stamp + 1]
    assert restore["uses"].startswith("actions/cache/restore@")
    assert save["uses"].startswith("actions/cache/save@")
    assert save["with"]["path"] == restore["with"]["path"] == "${{ runner.temp }}/drift-guard"

    job = tmp_path / "job"
    (job / "work").mkdir(parents=True)
    (job / "work" / "scripts").symlink_to(ROOT / "scripts")
    first = steps_run(steps[at], job)
    assert (first.code, first.output.get("go")) == (0, "true"), first.stdout + first.stderr
    ended = steps_run(steps[stamp], job)
    assert ended.code == 0, ended.stdout + ended.stderr
    again = steps_run(steps[at], job)
    assert (again.code, again.output.get("go")) == (0, "false"), again.stdout + again.stderr
    assert "the next may run from " in again.stdout
    assert "github.event_name" in steps[at]["env"].get("EVENT", ""), "the guard does not know a scheduled run"
    scheduled = steps_run(steps[at], job, exprs={"github.event_name": "schedule"})
    assert (scheduled.code, scheduled.output.get("go")) == (0, "true"), scheduled.stdout + scheduled.stderr

    ctx = {"steps.guard.outputs.go": "false", "github.ref": "refs/heads/main",
           "steps.sync.outputs.token": "t", "steps.callers.outputs.token": "t"}
    # But the spend line, which reads only the budget (a call GitHub does
    # not count) and writes only the job's summary.
    past = [x for x in steps[at + 1:] if "--spent" not in str(x.get("run", ""))]

    def runs(x):
        return "if" not in x or evaluate(x["if"], ctx)

    assert [x.get("name") for x in past if runs(x)] == [], "past the guard, these still run"
    ctx["steps.guard.outputs.go"] = "true"
    assert all(runs(x) for x in past)

    # Only a run that synced keeps its end (#1205): a dispatch off main, or
    # one without the App's sync token, never delays the next run on main.
    for kept in (steps[stamp], save):
        assert evaluate(kept["if"], ctx), kept.get("name")
        for nothing in ({"github.ref": "refs/heads/other", "steps.sync.outputs.token": ""},
                        {"steps.sync.outputs.token": ""}):
            assert not evaluate(kept["if"], {**ctx, **nothing}), (kept.get("name"), nothing)


class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


def load_sync():
    import importlib.util
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("sync_repos_1200", SYNC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITES = {"label": {"create", "edit", "delete"}, "issue": {"create", "edit", "comment", "close", "reopen"},
          "pr": {"create", "edit", "comment", "close", "merge"}}
FIELDS = {"-X", "--method", "-f", "-F", "--field", "--raw-field", "--input"}


def is_write(args):
    """A gh call that writes: a write verb, or an API call with a method or
    a body (gh api posts once a field is given)."""
    if args and args[0] in WRITES and len(args) > 1 and args[1] in WRITES[args[0]]:
        return True
    if args and args[0] == "api":
        method = next((args[i + 1] for i, a in enumerate(args) if a in ("-X", "--method") and i + 1 < len(args)), None)
        return method not in (None, "GET") or any(a in FIELDS - {"-X", "--method"} for a in args)
    return False


def test_c2_in_step_repository_gets_no_write(monkeypatch):
    mod = load_sync()
    conf = mod.load_yaml(str(ROOT / "repos.yml"))
    block = (ROOT / "agents-block.md").read_text(encoding="utf-8")
    labels = mod.read_labels()["labels"]
    name = "mine"
    repo = {"name": name, "defaultBranchRef": {"name": "main"}}
    monkeypatch.setattr(mod, "ORG", "o")
    monkeypatch.setattr(mod, "listed", lambda n: {} if n == name else None)
    # Everything as this repository keeps it: its labels (GitHub gives the
    # colour as it was written, its case aside), its shared files, the
    # AGENTS.md block and every caller it would write.
    have_labels = [{"name": str(l["name"]), "color": str(l["color"]).lower(), "description": str(l.get("description", ""))}
                   for l in mod.labels_for(repo, labels)]
    files = {p: c for p, c in (conf.get("files") or {}).items()}
    files["AGENTS.md"] = mod.with_block("# AGENTS.md\n\nThe repository's own rules.\n", block)
    files["CLAUDE.md"] = "@AGENTS.md\n"
    callers = mod.new_callers({}, conf, None, "main", name=name)
    files.update(callers)
    calls = []

    def fake(*args, check=True, input_text=None):
        calls.append(args)
        joined = " ".join(args)
        if args[:2] == ("label", "list"):
            return Out(json.dumps(have_labels))
        if args[:3] == ("api", "--paginate", "--slurp"):
            return Out("[[]]")
        if args[:2] == ("pr", "list"):
            return Out("[]")
        if joined == f"api repos/o/{name}/contents/.github/workflows":
            return Out(json.dumps([{"name": os.path.basename(p), "path": p} for p in callers]))
        for p, text in files.items():
            if args[:2] == ("api", f"repos/o/{name}/contents/{p}?ref=main") or args[:2] == ("api", f"repos/o/{name}/contents/{p}"):
                return Out(text)
        if is_write(args):
            return Out("")
        if "matching-refs/tags/v" in joined:
            current = max(int(v) for t in mod.templates().values() for v in mod.USES_RE.findall(t[0]))
            return Out(json.dumps([[{"ref": f"refs/tags/v{current}"}]]))
        out = Out("", 1, "gh: Not Found (HTTP 404)")
        if check:
            raise RuntimeError(f"gh {joined}: {out.stderr}")
        return out

    monkeypatch.setattr(mod, "gh", fake)
    # As the drift run syncs it: labels (and the retired ones), shared
    # files, callers; none a dry run.
    mod.sync_labels(repo, labels, False)
    assert mod.retire_labels(repo, False) == 0
    assert mod.delete_retired_labels(repo, False, run=fake) == 0
    mod.sync_files(repo, conf, block, False)
    verdict = mod.sync_callers(repo, conf, False)
    assert verdict["verdict"] == "in-step", verdict
    assert calls, "no read at all: the stand-in was not used"
    assert [c for c in calls if is_write(c)] == [], "a repository in step got a write call"

    # And one label out of step gets that one write alone.
    have_labels[0] = dict(have_labels[0], description="something else")
    calls.clear()
    mod.sync_labels(repo, labels, False)
    assert [c[:3] for c in calls if is_write(c)] == [("label", "create", have_labels[0]["name"])]


WRAPPER = ROOT / "scripts" / "gh-wait.sh"
# The fake gh behind the wrapper: `api rate_limit` gives what $DX_LEFT
# holds (the core calls left), and every other call takes one off it.
FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
left = os.environ["DX_LEFT"]
n = int(open(left).read())
if sys.argv[1:3] == ["api", "rate_limit"]:
    print(json.dumps({"resources": {"core": {"limit": 5000, "used": 5000 - n, "remaining": n, "reset": 1900000000},
                                    "graphql": {"limit": 5000, "used": 10, "remaining": 4990, "reset": 1900000000}}}))
    sys.exit(0)
open(left, "w").write(str(n - 1))
print("ok")
"""


def app_token_jobs():
    """[(workflow, job, steps)] of every job that holds an App token and
    puts the waiting gh on its PATH, and the drift check's."""
    out = []
    for path in sorted(FLOWS.glob("*.yml")):
        wf = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in (wf.get("jobs") or {}).items():
            steps = job.get("steps") or []
            app = any(str(s.get("uses", "")).startswith("actions/create-github-app-token@") for s in steps)
            waits = any("gh-wait.sh --install" in str(s.get("run", "")) for s in steps)
            if app and (waits or path.name == "org-drift.yml"):
                out.append((path.name, name, steps))
    return out


def test_c3_app_job_summary_names_spent_and_left(tmp_path):
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "gh").write_text(FAKE_GH)
    (fake / "gh").chmod(0o755)
    left = tmp_path / "left"
    left.write_text("4000")
    temp, gh_path, gh_env, summary = tmp_path / "temp", tmp_path / "path", tmp_path / "env", tmp_path / "summary"
    temp.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DX_RATE", "GITHUB_"))}
    env.update({"PATH": f"{fake}:{os.environ['PATH']}", "DX_LEFT": str(left), "RUNNER_TEMP": str(temp),
                "GITHUB_PATH": str(gh_path), "GITHUB_ENV": str(gh_env), "GITHUB_STEP_SUMMARY": str(summary)})
    ran = subprocess.run(["bash", str(WRAPPER), "--install", "15"], capture_output=True, text=True, env=env, timeout=30)
    assert ran.returncode == 0, ran.stderr
    # As the runner does: the job's later steps see what --install wrote.
    env.update(dict(l.split("=", 1) for l in gh_env.read_text().splitlines()))
    env["PATH"] = f"{gh_path.read_text().strip()}:{env['PATH']}"
    # The job's steps: three calls of its own, with the App's token;
    # meanwhile another job of the same App spends 100 of the shared budget.
    env["GH_TOKEN"] = "app-token"
    for _ in range(3):
        ran = subprocess.run(["gh", "issue", "view", "1"], capture_output=True, text=True, env=env, timeout=30)
        assert (ran.returncode, ran.stdout) == (0, "ok\n"), ran.stderr
    left.write_text(str(int(left.read_text()) - 100))
    # Its last step.
    ran = subprocess.run(["gh", "--spent"], capture_output=True, text=True, env=env, timeout=30)
    assert ran.returncode == 0, ran.stderr
    text = summary.read_text() if summary.exists() else ""
    assert "3 calls" in text, text
    assert "3897 of 5000" in text, text
    assert "103 of the App's budget spent since this job first called with this token" in text, text
    assert "app-token" not in "".join(p.read_text() for p in temp.rglob("*") if p.is_file())

    # A spend line read with another token (#1205: github.token, say) is
    # never compared with the App token's start: it says it cannot tell.
    summary.unlink()
    ran = subprocess.run(["gh", "--spent"], capture_output=True, text=True, timeout=30,
                         env={**env, "GH_TOKEN": "github-token"})
    assert ran.returncode == 0, ran.stderr
    text = summary.read_text()
    assert "spent since" not in text and "reset since" not in text, text
    assert "What it spent: unknown" in text, text

    # A summary is written even when the budget cannot be read at the end.
    summary.unlink()
    env["DX_LEFT"] = str(tmp_path / "gone")
    ran = subprocess.run(["gh", "--spent"], capture_output=True, text=True, env=env, timeout=30)
    assert ran.returncode == 0, ran.stderr
    assert "3 calls" in summary.read_text()

    # Every App-token job ends with that step, whatever its steps did, with
    # an App token to read the budget by; and the drift check waits too.
    jobs = app_token_jobs()
    assert any(w == "org-drift.yml" for w, _, _ in jobs)
    for wf, name, steps in jobs:
        assert any("gh-wait.sh --install" in str(s.get("run", "")) for s in steps), f"{wf} {name}: no waiting gh"
        # The last that calls the API; after it only the rate limit's note
        # (#925), read from a file.
        tail = [s for s in steps if s.get("id") != "rate"]
        assert all(s.get("id") == "rate" for s in steps[len(tail):]), f"{wf} {name}"
        last = tail[-1]
        assert "--spent" in str(last.get("run", "")), f"{wf} {name}: its summary names no spend"
        assert last.get("if") == "always()", f"{wf} {name}"
        assert "outputs.token" in str((last.get("env") or {}).get("GH_TOKEN", "")), f"{wf} {name}"
        spent_step_is_safe(tmp_path / wf / name, last)


# A waiting gh released before #1200 knows no --spent and passes it on to
# the real gh, which fails "unknown flag" (#1205): a stand-in of it.
OLD_WRAPPER = '#!/bin/sh\necho "gh $*" >> "$RUNNER_TEMP/old-calls"\necho "unknown flag: $1" >&2\nexit 1\n'


def spent_step_is_safe(where, last):
    """The spend line is a report: run as the runner does, it skips an
    older waiting gh (or none), and a failing one never fails the job."""
    for case, body in (("none", None), ("older", OLD_WRAPPER),
                       ("failing", "#!/bin/sh\n# knows --spent\necho broken >&2\nexit 1\n")):
        temp = where / case / "temp"
        if body is not None:
            (temp / "dx-gh").mkdir(parents=True)
            (temp / "dx-gh" / "gh").write_text(body)
            (temp / "dx-gh" / "gh").chmod(0o755)
        ran = steps_run(last, where / case, exprs={"steps.bot.outputs.token": "t"})
        assert ran.code == 0, (str(where), case, ran.stdout + ran.stderr)
        if case == "older":
            assert not (temp / "old-calls").exists(), (str(where), "an older waiting gh was given --spent")
        if case == "failing":
            assert "::notice::" in ran.stdout, (str(where), ran.stdout)


DECIDERS = ROOT / "scripts" / "deciders.py"
# The fake gh for deciders.py: the permission read answers as $ANSWER says
# (`limited`: a 403 with the rate-limit headers; `denied`: a 403 without
# them; `ok`: write access), with its headers as `gh api -i` prints them.
FAKE_PERMISSION = r"""#!/usr/bin/env python3
import json, os, sys
args = [a for a in sys.argv[1:] if a not in ("-i", "--include")]
if args[:2] == ["api", "rate_limit"]:
    print(json.dumps({"resources": {"core": {"limit": 5000, "remaining": 0, "reset": int(os.environ["RESET"])}}}))
    sys.exit(0)
if args[0] == "api" and args[1].endswith("/permission"):
    answer = os.environ["ANSWER"]
    if answer == "limited":
        print("HTTP/2.0 403 Forbidden\r\nX-Ratelimit-Limit: 5000\r\nX-Ratelimit-Remaining: 0\r\nX-Ratelimit-Reset: " + os.environ["RESET"] + "\r\n\r\n"
              + '{"message": "API rate limit exceeded for installation ID 1."}')
        print("gh: API rate limit exceeded for installation ID 1. (HTTP 403)", file=sys.stderr)
        sys.exit(1)
    if answer == "denied":
        print('HTTP/2.0 403 Forbidden\r\nX-Ratelimit-Limit: 5000\r\nX-Ratelimit-Remaining: 4999\r\n\r\n{"message": "Must have push access to view collaborator permission."}')
        print("gh: Must have push access to view collaborator permission. (HTTP 403)", file=sys.stderr)
        sys.exit(1)
    print('HTTP/2.0 200 OK\r\nX-Ratelimit-Remaining: 4999\r\n\r\n{"permission": "write", "role_name": "write"}')
    sys.exit(0)
print("gh: Not Found (HTTP 404)", file=sys.stderr)
sys.exit(1)
"""


def may(tmp_path, answer, reset):
    bin_ = tmp_path / "permbin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "gh").write_text(FAKE_PERMISSION)
    (bin_ / "gh").chmod(0o755)
    org_yml = tmp_path / "org.yml"
    org_yml.write_text("who-decides: writers\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_", "DECIDERS_"))}
    env.update({"PATH": f"{bin_}:{os.environ['PATH']}", "ANSWER": answer, "RESET": str(reset),
                "GITHUB_REPOSITORY": "o/r", "NUMBER": "7", "DX_ORG_YML": str(org_yml)})
    return subprocess.run([sys.executable, str(DECIDERS), "may", "accepted", "eve"], capture_output=True, text=True, env=env, timeout=60)


def test_c4_rate_limited_deciders_read_keeps_accepted(tmp_path, monkeypatch):
    import steps
    reset = int(time.time()) + 1200
    # deciders.py tells the rate limit (a 403 whose headers say no call is
    # left) from a denial, and from a decider.
    limited = may(tmp_path, "limited", reset)
    assert limited.returncode == 3, limited.stdout + limited.stderr
    assert limited.stdout.strip().splitlines()[-1] == f"rate_limited={reset}"
    denied = may(tmp_path, "denied", reset)
    assert denied.returncode == 1, denied.stdout + denied.stderr
    assert may(tmp_path, "ok", reset).returncode == 0

    # The guard: on the rate limit the label stays (no call at all), and it
    # says when to read again.
    ready = steps.workflow("issue-accepted.yml")["jobs"]["ready"]
    where = {x.get("id"): x for x in ready["steps"] if x.get("id")}

    # One decision for both reads (#1205): the same script, never two
    # copies of the shell that can drift.
    assert where["guard"]["run"].strip() == where["guard-after"]["run"].strip() == "bash .dx-central/scripts/accept-guard.sh"
    real = (ROOT / "scripts" / "accept-guard.sh").read_text()

    def guard(key, rc, out, name, labels="accepted"):
        decider = f"import sys\nprint({out!r})\nsys.exit({rc})\n"
        gh = f"case \"$*\" in *labels*) printf '%s\\n' {labels!r} | tr ',' '\\n' ;; esac"
        return steps.run(where[key], tmp_path / name, central=False, stubs={"gh": gh},
                         files={".dx-central/scripts/deciders.py": decider, ".dx-central/scripts/accept-guard.sh": real},
                         exprs={"inputs.label": "accepted", "github.event.issue.number": "7", "github.event.sender.login": "eve"})

    def writes(ran):
        return [c for c in ran.of("gh") if c[:2] != ["api", "repos/o/r/issues/7/labels"]]

    first = guard("guard", 3, f"rate_limited={reset}", "first")
    assert first.code == 0, first.stdout + first.stderr
    assert first.calls == [], "the label was touched on a rate limit"
    assert first.output == {"reset": str(reset)}

    # After the reset: it waits for it, with a fresh App token, and reads again.
    assert "guard-after" in where, "nothing reads who may add it again after the reset"
    wait = next(x for x in ready["steps"] if "--until" in str(x.get("run", "")))
    names = [x.get("id") or x.get("name") for x in ready["steps"]]
    assert names.index("guard") < names.index(wait.get("id") or wait.get("name")) < names.index("bot-after") < names.index("guard-after")
    assert where["bot-after"]["uses"].startswith("actions/create-github-app-token@")
    assert "steps.bot-after.outputs.token" in where["guard-after"]["env"]["GH_TOKEN"]
    assert int(ready["timeout-minutes"]) * 60 > 4500, "the job ends before the longest wait"
    ctx = {"steps.guard.outputs.reset": str(reset), "steps.bot-after.outputs.token": "t", "github.event.action": "labeled",
           "steps.bot.outputs.token": "t"}
    for x in (wait, where["bot-after"], where["guard-after"]):
        assert steps.evaluate(x["if"], ctx) is True
        assert steps.evaluate(x["if"], dict(ctx, **{"steps.guard.outputs.reset": ""})) is False

    # No second token (#1205): the label stays unchecked, and the job says
    # so and fails, never a quiet green run.
    lost = next((x for x in ready["steps"] if x.get("id") == "after-lost"), None)
    assert lost is not None, "a failed second token is said nowhere"
    nok = dict(ctx, **{"steps.bot-after.outputs.token": ""})
    assert steps.evaluate(lost["if"], nok) is True
    assert steps.evaluate(lost["if"], ctx) is False
    assert steps.evaluate(lost["if"], dict(nok, **{"steps.guard.outputs.reset": ""})) is False
    said = steps.run(lost, tmp_path / "lost", central=False, exprs={"inputs.label": "accepted"})
    assert said.code != 0 and "::error" in said.stdout and "accepted" in said.stdout

    # A decider after the reset: the check runs. Still limited: the label
    # stays and nothing is checked nor sealed. Anyone else: it comes off.
    passed = guard("guard-after", 0, "eve may", "after-ok")
    assert (passed.code, writes(passed), passed.output) == (0, [], {"passed": "true"})
    still = guard("guard-after", 3, f"rate_limited={reset}", "after-limited")
    assert (still.code, writes(still), still.output) == (0, [], {"refused": "true"})
    # A maintainer who took the label off during the wait holds the issue:
    # nothing is checked nor sealed, and nothing is written (#1205).
    held = guard("guard-after", 0, "eve may", "after-held", labels="bug")
    assert (held.code, writes(held), held.output) == (0, [], {"refused": "true"})
    no = guard("guard-after", 1, "eve may not", "after-no")
    assert no.output == {"refused": "true"} and writes(no)[0][-2:] == ["--remove-label", "accepted"]

    monkeypatch.setitem(steps.FUNCS, "hashFiles", lambda *paths: "abc")
    base = dict(ctx, **{"steps.guard.outputs.refused": "", "steps.guard-after.outputs.refused": "", "steps.guard-after.outputs.passed": ""})
    for x in ready["steps"]:
        if x.get("id") == "check" or x.get("name", "").startswith("Assign it"):
            assert steps.evaluate(x["if"], base) is False, f"{x.get('name')} runs before who may add it is known"
            assert steps.evaluate(x["if"], dict(base, **{"steps.guard-after.outputs.passed": "true"})) is True, x.get("name")
            assert steps.evaluate(x["if"], dict(base, **{"steps.guard.outputs.reset": ""})) is True, x.get("name")


def test_c4_triage_never_takes_a_rate_limit_for_a_denial(tmp_path):
    """issue-triage.yml's `steer` (#1205): a read of who may add
    `autopilot:continue` or `expedite` that meets the rate limit keeps the
    label, waits for the reset and reads again, as issue-accepted.yml does."""
    import steps
    reset = int(time.time()) + 1200
    job = steps.workflow("issue-triage.yml")["jobs"]["steer"]
    where = {x.get("id"): x for x in job["steps"] if x.get("id")}
    files = {".dx-central/scripts/steer-guard.sh": (ROOT / "scripts" / "steer-guard.sh").read_text()}

    def steer(key, label, rc, out, name, labels=None):
        decider = f"import sys\nprint({out!r})\nsys.exit({rc})\n"
        gh = f"case \"$*\" in *labels*) printf '%s\\n' {(labels or label)!r} | tr ',' '\\n' ;; esac"
        return steps.run(where[key], tmp_path / name, central=False, stubs={"gh": gh},
                         files={**files, ".dx-central/scripts/deciders.py": decider},
                         exprs={"github.event.label.name": label, "github.event.issue.number": "7",
                                "github.event.sender.login": "eve"})

    def writes(ran):
        return [c for c in ran.of("gh") if c[:2] != ["api", "repos/o/r/issues/7/labels"]]

    for label in ("autopilot:continue", "expedite"):
        first = steer("may", label, 3, f"rate_limited={reset}", f"first-{label}")
        assert first.code == 0, first.stdout + first.stderr
        assert first.calls == [], f"{label} was touched on a rate limit: {first.calls}"
        assert first.output == {"ok": "false", "reset": str(reset)}
    # A real denial still takes it off.
    no = steer("may", "autopilot:continue", 1, "eve may not", "no")
    assert writes(no)[0][-2:] == ["--remove-label", "autopilot:continue"]

    # The wait, a fresh token and the read after it; the job outlasts the wait.
    assert "may-after" in where, "nothing reads who may add it again after the reset"
    wait = next(x for x in job["steps"] if "--until" in str(x.get("run", "")))
    ids = [x.get("id") or x.get("name") for x in job["steps"]]
    assert ids.index("may") < ids.index(wait.get("name")) < ids.index("bot-after") < ids.index("may-after")
    assert "steps.bot-after.outputs.token" in where["may-after"]["env"]["GH_TOKEN"]
    assert int(job["timeout-minutes"]) * 60 > 4500, "the job ends before the longest wait"
    tctx = {"steps.may.outputs.reset": str(reset), "steps.bot-after.outputs.token": "t"}
    for x in (wait, where["bot-after"], where["may-after"]):
        assert steps.evaluate(x["if"], tctx) is True
        assert steps.evaluate(x["if"], dict(tctx, **{"steps.may.outputs.reset": ""})) is False
    assert where["may"]["run"].strip() == where["may-after"]["run"].strip() == "bash .dx-central/scripts/steer-guard.sh"

    passed = steer("may-after", "autopilot:continue", 0, "eve may", "after-ok")
    assert (passed.code, writes(passed), passed.output) == (0, [], {"ok": "true", "sweep": "true"})
    # Still limited after the reset: fail closed (#1205). The label comes
    # off as unverified, so the sweep never acts on it, with a comment that
    # asks to put it back and never reads as a denial.
    still = steer("may-after", "autopilot:continue", 3, f"rate_limited={reset}", "after-limited")
    assert (still.code, still.output) == (0, {"ok": "false"}), still.stdout + still.stderr
    assert writes(still)[0][-2:] == ["--remove-label", "autopilot:continue"], still.calls
    said = [c[c.index("--body") + 1] for c in writes(still) if c[:2] == ["issue", "comment"]]
    assert len(said) == 1 and "no way to verify" in said[0] and "put it back" in said[0], said
    assert "Nothing was refused" in said[0] and "may not" not in said[0] and "does not continue" not in said[0], said

    # No token after the reset: the same, with the first token, and the job fails.
    lost = where.get("after-lost")
    assert lost is not None, "a failed second token is said nowhere"
    assert steps.evaluate(lost["if"], dict(tctx, **{"steps.bot-after.outputs.token": ""})) is True
    assert steps.evaluate(lost["if"], tctx) is False
    assert steps.evaluate(where["may-after"]["if"], dict(tctx, **{"steps.bot-after.outputs.token": ""})) is False
    gone = steps.run(lost, tmp_path / "lost", central=False, stubs={"gh": ""}, files=files,
                     exprs={"github.event.label.name": "expedite", "github.event.issue.number": "7", "github.event.sender.login": "eve"})
    assert gone.code != 0 and "::error" in gone.stdout, gone.stdout + gone.stderr
    assert writes(gone)[0][-2:] == ["--remove-label", "expedite"], gone.calls
    held = steer("may-after", "autopilot:continue", 0, "eve may", "after-held", labels="bug")
    assert (held.code, writes(held), held.output) == (0, [], {"ok": "false"})
    # The job's verdict is the read after the reset when there was one.
    assert "steps.may-after.outputs.ok" in job["outputs"]["ok"]
