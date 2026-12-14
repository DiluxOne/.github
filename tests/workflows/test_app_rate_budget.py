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

    ctx = {"steps.guard.outputs.go": "false", "github.ref": "refs/heads/main",
           "steps.sync.outputs.token": "t", "steps.callers.outputs.token": "t"}
    past = steps[at + 1:]

    def runs(x):
        return "if" not in x or evaluate(x["if"], ctx)

    assert [x.get("name") for x in past if runs(x)] == [], "past the guard, these still run"
    ctx["steps.guard.outputs.go"] = "true"
    assert all(runs(x) for x in past)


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
