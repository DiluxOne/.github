"""#1440: the sweep reads every page of a head's checks and of the open
pull requests, and says a read it could not finish instead of judging on
part of it. `all_pages`, `read_head_checks` with `head_check_steps`,
`open_prs`, `sweep_decision_rerun` with a fake `gh`, and the sweep's
"Bring each one in step" in autopilot-sweep.yml."""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[2]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_every_page", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CANCELLED = (221, 225, 229)


def check_run(i, total):
    concl = "cancelled" if i in CANCELLED else "success"
    return {"id": i, "name": f"check {i}", "status": "completed", "conclusion": concl, "app": {"slug": "github-actions"},
            "details_url": f"https://github.com/o/r/actions/runs/{5000 + i}/job/{i}", "html_url": f"u{i}",
            "started_at": "2026-12-20T10:00:00Z", "completed_at": "2026-12-20T10:05:00Z"}


def head_read(total=230, served=None, seen=None):
    """A fake `gh` for read_head_checks: TOTAL check runs at the head,
    SERVED of them read (all, by default), 100 a page, every page with
    GitHub's `total_count`."""
    served = total if served is None else served

    def read(*args):
        if seen is not None:
            seen.append(args)
        path = args[1]
        if "rules/branches" in path:
            return "[]"
        if path.endswith("branches/main"):
            return "{}"
        if "check-runs" in path:
            assert "--paginate" in args, "every page of the head's check runs is read"
            ids = list(range(1, served + 1))
            pages = [ids[i:i + 100] for i in range(0, len(ids), 100)]
            return json.dumps([{"total_count": total, "check_runs": [check_run(i, total) for i in page]} for page in pages])
        if "actions/runs?" in path:
            return json.dumps([{"total_count": 0, "workflow_runs": []}])
        if path.endswith("/logs"):
            return "Run tests\n##[error]The operation was canceled."
        raise AssertionError(args)

    return read


def test_c1_230_checks_over_three_pages_rerun_each_cancelled_one():
    ap = autopilot()
    assert callable(getattr(ap, "all_pages", None)), "the head's checks are read through the shared reader of every page"
    # The shared reader follows every page and flattens them.
    pages = json.dumps([{"total_count": 230, "check_runs": [{"id": i} for i in range(a, b)]}
                        for a, b in ((1, 101), (101, 201), (201, 231))])
    assert len(ap.all_pages(lambda *a: pages, "repos/o/r/commits/abc/check-runs?filter=all&per_page=100", "check_runs")) == 230
    seen = []
    required, runs, busy = ap.read_head_checks("o/r", "abc", "main", read=head_read(seen=seen))
    assert len(runs) == 230 and busy == [] and required == []
    steps = ap.head_check_steps(required, runs, busy)
    assert sorted((s["step"], s["id"]) for s in steps) == [("rerun", i) for i in CANCELLED]
