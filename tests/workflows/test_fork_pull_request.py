"""A fork's pull request, through GitHub's two-step pattern (#1043 C3).

Step one, on the fork's `pull_request`: `issues.yml` runs one job,
`fork-record`, with `permissions: {}`, no secrets and no checkout, which
records the pull request's number and action in an artifact
(fork-pull-request.yml). Step two, `issues-fork.yml` on `workflow_run` of
`Issues`, from the default branch and with the secrets: `fork-pr.py read`
checks the artifact against what GitHub recorded on the run and the
pull request the API returns, and the claim, the board and the sweep run
from the pull request's metadata only, never its code, and never with its
branch name or title in a shell command."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

from steps import FUNCS, evaluate

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
CALLERS = (ROOT / "workflow-templates/issues.yml", WF / "issues.yml")
FORK_CALLERS = (ROOT / "workflow-templates/issues-fork.yml", WF / "issues-fork.yml")
PATH_RE = re.compile(r"\b((?:github|inputs|needs|vars|secrets|steps)\.[A-Za-z0-9_.*-]+)")
SHA = "a" * 40


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def holds(expr, ctx):
    expr = re.sub(r"^\$\{\{\s*|\s*\}\}$", "", " ".join(str(expr).split()))
    full = {p: "" for p in PATH_RE.findall(expr)}
    full.update({"true": True, "false": False})
    full.update(ctx)
    FUNCS.setdefault("join", lambda seq, sep: sep.join(seq or []))
    return evaluate(expr, full)


FORK_PR = {"github.event_name": "pull_request", "github.repository": "o/r", "github.event.action": "opened",
           "github.event.pull_request.head.repo.full_name": "someone/r", "github.event.pull_request.merged": False,
           "github.event.pull_request.base.ref": "main", "github.event.repository.default_branch": "main",
           "github.event.issue.labels.*.name": []}


def all_steps(doc):
    return [s for j in (doc.get("jobs") or {}).values() for s in (j.get("steps") or [])]


def test_a_forks_pull_request_runs_one_job_with_no_permissions_no_secrets_and_no_checkout():
    for path in CALLERS:
        jobs = load(path)["jobs"]
        running = [name for name, job in jobs.items() if "if" not in job or holds(job["if"], FORK_PR)]
        assert running == ["fork-record"], (path, running)
        job = jobs["fork-record"]
        assert job["permissions"] == {} and "secrets" not in job, path
        assert job["uses"].endswith(("/fork-pull-request.yml", "/fork-pull-request.yml@v7")) and job["with"] == {"mode": "pull_request"}, path
        # And a same-repository pull request does not record.
        assert holds(job["if"], dict(FORK_PR, **{"github.event.pull_request.head.repo.full_name": "o/r"})) is False, path
    record = load(WF / "fork-pull-request.yml")["jobs"]["record"]
    assert record["permissions"] == {}
    assert holds(record["if"], {"inputs.mode": "pull_request"}) is True and holds(record["if"], {"inputs.mode": "workflow_run"}) is False
    assert not any("checkout" in str(s.get("uses", "")) for s in record["steps"])
    upload = [s for s in record["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    assert len(upload) == 1 and upload[0]["with"]["name"] == "fork-pull-request"
    # The two lines reach the file through env: alone.
    write = next(s for s in record["steps"] if "run" in s)
    assert "${{" not in write["run"]
    assert write["env"] == {"NUMBER": "${{ github.event.pull_request.number }}", "ACTION": "${{ github.event.action }}"}


def test_issues_fork_runs_on_the_issues_runs_and_checks_out_nothing():
    for path in FORK_CALLERS:
        doc = load(path)
        assert doc["name"] == "Issues (forks)"
        assert doc.get(True, doc.get("on")) == {"workflow_run": {"workflows": ["Issues"], "types": ["completed"]}}, path
        jobs = doc["jobs"]
        read = jobs["pull-request"]
        assert read["permissions"] == {"actions": "read", "pull-requests": "read"} and "secrets" not in read, path
        assert read["with"] == {"mode": "workflow_run"}, path
        run = {"github.event.workflow_run.event": "pull_request", "github.event.workflow_run.conclusion": "success",
               "github.event.workflow_run.head_repository.full_name": "someone/r", "github.repository": "o/r"}
        assert holds(read["if"], run) is True, path
        assert holds(read["if"], dict(run, **{"github.event.workflow_run.head_repository.full_name": "o/r"})) is False, path
        assert holds(read["if"], dict(run, **{"github.event.workflow_run.event": "issues"})) is False, path
        for name in ("claim", "waiting", "autopilot-sweep"):
            assert jobs[name]["needs"] == "pull-request", (path, name)
        assert jobs["claim"]["with"] == {"pull-request": "${{ needs.pull-request.outputs.number }}",
                                         "pull-request-action": "${{ needs.pull-request.outputs.action }}"}, path
        assert jobs["waiting"]["with"] == {"pull-request": "${{ needs.pull-request.outputs.number }}"}, path
        assert jobs["autopilot-sweep"]["with"] == {"repo": "${{ github.repository }}"}, path
        assert "needs.pull-request.outputs.sweep == 'true'" in jobs["autopilot-sweep"]["if"], path
    for name in ("issues-fork.yml", "fork-pull-request.yml", "issue-claim.yml", "waiting-update.yml", "autopilot-sweep.yml"):
        assert not any("actions/checkout" in str(s.get("uses", "")) for s in all_steps(load(WF / name))), name


def test_no_run_interpolates_the_runs_or_the_pull_requests_fields():
    for path in FORK_CALLERS + (WF / "fork-pull-request.yml",):
        for s in all_steps(load(path)):
            text = str(s.get("run", ""))
            assert "${{" not in text or not re.search(r"\$\{\{[^}]*(github\.event|inputs\.|needs\.)", text), (path, text)
    # The claim's and the board's steps that read the fork's pull request
    # take its number and action through env: too.
    for name, job in (("issue-claim.yml", "claim"), ("waiting-update.yml", "update")):
        for s in load(WF / name)["jobs"][job]["steps"]:
            assert "inputs.pull-request" not in str(s.get("run", "")), name
    for name, inputs in (("issue-claim.yml", {"pull-request", "pull-request-action"}), ("waiting-update.yml", {"pull-request"})):
        declared = load(WF / name)[True]["workflow_call"]["inputs"]
        assert inputs <= set(declared) and all(declared[i]["default"] == "" for i in inputs), name


def test_the_claim_and_the_board_run_for_the_forks_pull_request_on_workflow_run():
    run = {"github.event_name": "workflow_run", "inputs.pull-request": "5", "github.event.issue.labels.*.name": []}
    for name, job in (("issue-claim.yml", "claim"), ("waiting-update.yml", "update")):
        j = load(WF / name)["jobs"][job]
        assert holds(j["if"], run) is True, name
        assert holds(j["if"], dict(run, **{"inputs.pull-request": ""})) is False, name
        assert "inputs.pull-request" in j["concurrency"]["group"], name


def gh_stub(tmp_path, pr):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (tmp_path / "pr.json").write_text(json.dumps(pr))
    calls = tmp_path / "calls.jsonl"
    calls.write_text("")
    gh = bin_dir / "gh"
    gh.write_text("#!/usr/bin/env bash\npython3 -c 'import json, sys; print(json.dumps(sys.argv[1:]))' \"$@\" >> \"$DX_CALLS\"\n"
                  f"case \"$*\" in *collaborators*) echo none;; *pulls/5*) cat '{tmp_path / 'pr.json'}';; *closingIssuesReferences*) echo '{{\"closingIssuesReferences\": []}}';; esac\n")
    gh.chmod(0o755)
    return bin_dir, calls


def env_for(tmp_path, bin_dir, calls, event):
    path = tmp_path / "event.json"
    path.write_text(json.dumps(event))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_EVENT"))}
    env.update({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "DX_CALLS": str(calls), "GITHUB_REPOSITORY": "o/r",
                "GITHUB_EVENT_NAME": "workflow_run", "GITHUB_EVENT_PATH": str(path), "GITHUB_OUTPUT": str(tmp_path / "out")})
    (tmp_path / "out").write_text("")
    return env


def the_pr(state="open", merged=False, sha=SHA, head="someone/r", base="main"):
    return {"number": 5, "state": state, "merged": merged, "user": {"login": "a-person", "type": "User"},
            "head": {"sha": sha, "ref": "main; rm -rf /", "repo": {"full_name": head}}, "base": {"ref": base},
            "title": "$(touch /tmp/pwned)", "created_at": "2026-12-10T00:00:00Z"}


RUN_EVENT = {"workflow_run": {"id": 9, "event": "pull_request", "head_sha": SHA, "head_repository": {"full_name": "someone/r"}},
             "repository": {"full_name": "o/r", "name": "r", "default_branch": "main"}}


def read(tmp_path, artifact, pr=None, event=None):
    bin_dir, calls = gh_stub(tmp_path, pr or the_pr())
    art = tmp_path / "pull-request.txt"
    art.write_text(artifact)
    env = env_for(tmp_path, bin_dir, calls, event or RUN_EVENT)
    got = subprocess.run([sys.executable, str(ROOT / "scripts/fork-pr.py"), "read", str(art)], env=env, capture_output=True, text=True)
    out = dict(line.split("=", 1) for line in (tmp_path / "out").read_text().splitlines() if "=" in line)
    return got.returncode, out


def test_read_accepts_a_valid_artifact(tmp_path):
    code, out = read(tmp_path, "5\nsynchronize\n")
    assert code == 0 and out == {"number": "5", "action": "synchronize", "sweep": "false"}
    code, out = read(tmp_path, "5\nclosed\n", pr=the_pr(state="closed", merged=True))
    assert code == 0 and out == {"number": "5", "action": "closed", "sweep": "true"}
    code, out = read(tmp_path, "5\nclosed\n", pr=the_pr(state="closed", merged=True, base="other"))
    assert code == 0 and out["sweep"] == "false"


def test_read_refuses_what_it_cannot_trust(tmp_path):
    for artifact, pr, event in (
        ("5x\nopened\n", None, None),                                 # a number that is not one
        ("05\nopened\n", None, None),
        ("$(id)\nopened\n", None, None),
        ("5\nlabeled\n", None, None),                                 # an action it does not know
        ("5\n", None, None),
        ("5\nopened\n", the_pr(sha="b" * 40), None),                  # another head than the run's
        ("5\nopened\n", the_pr(head="other/r"), None),                # another head repository than the run's
        ("5\nopened\n", the_pr(head="o/r"),                           # a same-repository head
         dict(RUN_EVENT, workflow_run=dict(RUN_EVENT["workflow_run"], head_repository={"full_name": "o/r"}))),
        ("5\nclosed\n", the_pr(state="open"), None),                  # a `closed` the API does not confirm
    ):
        code, out = read(tmp_path, artifact, pr, event)
        assert code != 0 and "number" not in out, (artifact, pr, event)
    code, out = read(tmp_path, "5\nopened\n" + "x" * 100000)
    assert code != 0


def test_event_builds_what_claims_on_pull_request_reads(tmp_path):
    bin_dir, calls = gh_stub(tmp_path, the_pr())
    env = env_for(tmp_path, bin_dir, calls, RUN_EVENT)
    got = subprocess.run([sys.executable, str(ROOT / "scripts/fork-pr.py"), "event", "5", "synchronize"], env=env, capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    event = json.loads(got.stdout)
    assert event["action"] == "synchronize" and event["pull_request"] == the_pr() and event["repository"]["full_name"] == "o/r"
    for bad in (["5x", "opened"], ["5", "labeled"]):
        assert subprocess.run([sys.executable, str(ROOT / "scripts/fork-pr.py"), "event", *bad], env=env, capture_output=True, text=True).returncode != 0
    # claim.py reads it through DX_EVENT_PATH and DX_EVENT_NAME, before GITHUB_EVENT_*.
    (tmp_path / "rebuilt.json").write_text(got.stdout)
    calls.write_text("")
    env.update({"DX_EVENT_PATH": str(tmp_path / "rebuilt.json"), "DX_EVENT_NAME": "pull_request"})
    ran = subprocess.run([sys.executable, str(ROOT / "scripts/claim.py"), "event"], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    made = [json.loads(line) for line in calls.read_text().splitlines() if line.strip()]
    # The open-prs limit is read on a `synchronize` too (#1043): the
    # person's permission, their open pull requests, then the issues it closes.
    assert made[0][:2] == ["api", "repos/o/r/collaborators/a-person/permission"]
    assert made[1][:3] == ["api", "-X", "GET"] and "q=org:o is:pr is:open author:a-person" in made[1]
    assert made[2:] == [["pr", "view", "5", "--repo", "o/r", "--json", "closingIssuesReferences"]]


def limit_stub(tmp_path, permission, found):
    """gh for claim.py: PERMISSION for the person (FAIL: the read fails),
    FOUND (url created_at lines) for their open pull requests, no issue
    closed by #5."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (tmp_path / "found.txt").write_text("".join(f"{u} {c}\n" for u, c in found))
    calls = tmp_path / "calls.jsonl"
    calls.write_text("")
    gh = bin_dir / "gh"
    gh.write_text("#!/usr/bin/env bash\npython3 -c 'import json, sys; print(json.dumps(sys.argv[1:]))' \"$@\" >> \"$DX_CALLS\"\n"
                  f"case \"$*\" in *collaborators*) [ {permission} = FAIL ] && {{ echo 'HTTP 502' >&2; exit 1; }}; echo {permission};; *search/issues*) cat '{tmp_path / 'found.txt'}';; "
                  "*closingIssuesReferences*) echo '{\"closingIssuesReferences\": []}';; esac\n")
    gh.chmod(0o755)
    return bin_dir, calls


def run_claim_event(tmp_path, action, permission, found, created="2026-12-10T00:00:00Z"):
    bin_dir, calls = limit_stub(tmp_path, permission, found)
    env = env_for(tmp_path, bin_dir, calls, RUN_EVENT)
    (tmp_path / "rebuilt.json").write_text(json.dumps({"action": action, "pull_request": dict(the_pr(), created_at=created),
                                                       "repository": {"full_name": "o/r"}}))
    env.update({"DX_EVENT_PATH": str(tmp_path / "rebuilt.json"), "DX_EVENT_NAME": "pull_request"})
    ran = subprocess.run([sys.executable, str(ROOT / "scripts/claim.py"), "event"], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return [json.loads(line) for line in calls.read_text().splitlines() if line.strip()]


OLDER = [("https://github.com/o/a/pull/1", "2026-12-01T00:00:00Z"), ("https://github.com/o/b/pull/2", "2026-12-02T00:00:00Z"),
         ("https://github.com/o/r/pull/5", "2026-12-10T00:00:00Z")]


def closed(made):
    return [c for c in made if c[:2] == ["pr", "close"]]


def test_a_fork_that_says_synchronize_on_its_third_open_pull_request_is_still_held_to_the_limit(tmp_path):
    # The fork's own run writes the action (#1043): it cannot skip the
    # limit by never saying `opened`.
    made = run_claim_event(tmp_path, "synchronize", "read", OLDER)
    assert len(closed(made)) == 1 and closed(made)[0][2] == "5"
    assert "https://github.com/o/a/pull/1" in closed(made)[0][-1]


def test_a_push_to_an_older_pull_request_never_closes_it_for_a_newer_one(tmp_path):
    newer = [("https://github.com/o/a/pull/1", "2026-12-11T00:00:00Z"), ("https://github.com/o/b/pull/2", "2026-12-12T00:00:00Z"),
             ("https://github.com/o/r/pull/5", "2026-12-10T00:00:00Z")]
    assert closed(run_claim_event(tmp_path, "synchronize", "read", newer)) == []
    # ... while an `opened` or `reopened` counts every other one (choice 3a).
    assert len(closed(run_claim_event(tmp_path, "reopened", "read", newer))) == 1


def test_a_writer_and_a_closed_pull_request_are_not_held_to_it(tmp_path):
    assert closed(run_claim_event(tmp_path, "synchronize", "write", OLDER)) == []
    made = run_claim_event(tmp_path, "closed", "read", OLDER)
    assert closed(made) == [] and not any("search/issues" in c for c in made)


def test_a_permission_read_that_fails_closes_nothing(tmp_path):
    # "Could not tell" is not "no write access": a maintainer whose read
    # fails once is never held to an outside contributor's limit.
    made = run_claim_event(tmp_path, "synchronize", "FAIL", OLDER)
    assert closed(made) == [] and not any("search/issues" in c for c in made)


def test_every_repository_gets_the_fork_caller():
    conf = load(ROOT / "repos.yml")
    assert "issues-fork.yml" in conf["callers"]["every-repository"]
    assert "issues-fork.yml" in load(ROOT / "kinds/engine-test/pack.yml")["callers"]
    props = json.loads((ROOT / "workflow-templates/issues-fork.properties.json").read_text(encoding="utf-8"))
    assert props["name"] and props["description"]
    scripts = load(WF / "pull-request.yml")["jobs"]["scripts-1"]["steps"]
    assert any(s.get("run") == "python3 scripts/fork-pr.py --test" for s in scripts)
