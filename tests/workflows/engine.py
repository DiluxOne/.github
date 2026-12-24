"""The pull request engine's context, for a test of a job's condition (#1610).

Before #1610 the review, the merge decision, the fix round, the waiting
view and the screenshots ran in pull-request.yml and pull-request-edited.yml,
their conditions over `github.event.pull_request` and the gates' `needs`.
They run in pull-request-engine.yml now, over the outputs of its `read` job
(scripts/pr-run.py accept). `engine_ctx` turns the context a test wrote for
the `pull_request` run into the engine's: the gates become the pull
request's run's jobs, the event's pull request the API's, and `accept`
gives `needs.read.outputs.*`, so the same cases hold the engine's jobs.

Not a test file: pytest collects only `test_*.py`."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHA = "e" * 40
GATE_JOBS = {"conventions": "conventions / Conventions (branch, title, commits)", "actionlint": "actionlint",
             "scripts": "Scripts (self-tests)", "security-gate": "security-gate / Security gate", "test-first": "test-first / Test first"}


def pr_run():
    spec = importlib.util.spec_from_file_location("pr_run", ROOT / "scripts/pr-run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_outputs(ctx, workflow=None):
    """`read`'s outputs for the pull_request run CTX describes."""
    g = ctx.get
    action = g("github.event.action") or "synchronize"
    workflow = workflow or ("Pull request edited" if action == "edited" else "Pull request")
    repo = g("github.repository") or "o/r"
    jobs = [{"name": name, "conclusion": g(f"needs.{gate}.result")} for gate, name in GATE_JOBS.items()
            if g(f"needs.{gate}.result") not in (None, "", "skipped")]
    head_repo = g("github.event.pull_request.head.repo.full_name") or repo
    pr = {"number": int(g("github.event.pull_request.number") or 9), "state": "open",
          "draft": bool(g("github.event.pull_request.draft")),
          "user": {"login": g("github.event.pull_request.user.login") or "", "type": g("github.event.pull_request.user.type") or "User"},
          "labels": [{"name": n} for n in g("github.event.pull_request.labels.*.name") or []],
          "head": {"sha": SHA, "ref": g("github.event.pull_request.head.ref") or "feat/9-x", "repo": {"full_name": head_repo}},
          "base": {"sha": "b" * 40, "ref": "main"}}
    run = {"event": g("github.event_name") or "pull_request", "head_sha": SHA, "head_repository": {"full_name": head_repo}}
    return pr_run().accept(str(pr["number"]), action, pr, run, workflow, repo, jobs, g("vars.DX_BOT_LOGIN") or "")


def engine_ctx(ctx, workflow=None):
    """CTX, a pull_request run's, as the engine's job conditions read it."""
    out = {k: v for k, v in ctx.items()
           if not k.startswith("github.event") and not any(k.startswith(f"needs.{g}.") for g in GATE_JOBS)}
    out.update({f"needs.read.outputs.{k}": v for k, v in read_outputs(ctx, workflow).items()})
    out.setdefault("github.repository", ctx.get("github.repository") or "o/r")
    out["github.event.workflow_run.id"] = 1
    return out
