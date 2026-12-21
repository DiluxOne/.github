"""#1457: a capped review is not left waiting for a person only because the
engine merged main into the pull request. When every commit since the last
reviewed head is a clean merge of the default branch (git recomputes it and
gets the same tree), `review-count.py mode` says `reuse` and `carry` stamps
the last verdict with the new head, so G7 reads it as any other. Anything
else (a commit of its own, a merge whose conflicts were resolved, an
amended merge) is reviewed as today, the cap included. Real git repos."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/review-count.py"
GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
}
ANSWERED_NO = {k: {"answer": "no"} for k in ("security", "access", "rules", "no-way-back")}


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=GIT_ENV)
    return r


def ok(repo, *args):
    r = git(repo, *args)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def write(repo, name, text):
    (repo / name).write_text(text)
    ok(repo, "add", name)


def repo_with_reviewed_head(tmp_path):
    """main with a.txt; the branch `pr` adds b.txt (the reviewed head, LAST);
    main then moves on with c.txt."""
    repo = tmp_path / "r"
    repo.mkdir()
    ok(repo, "init", "-q", "-b", "main")
    write(repo, "a.txt", "one\ntwo\nthree\n")
    ok(repo, "commit", "-q", "-m", "base")
    ok(repo, "checkout", "-q", "-b", "pr")
    write(repo, "b.txt", "mine\n")
    ok(repo, "commit", "-q", "-m", "feat: mine")
    last = ok(repo, "rev-parse", "HEAD")
    ok(repo, "checkout", "-q", "main")
    write(repo, "c.txt", "main's\n")
    ok(repo, "commit", "-q", "-m", "main moves")
    ok(repo, "checkout", "-q", "pr")
    return repo, last


def clean_merges(repo, last, head, base):
    r = subprocess.run([sys.executable, str(SCRIPT), "clean-merges", last, head, base],
                       capture_output=True, text=True, cwd=str(repo), env=GIT_ENV)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def mode(state):
    r = subprocess.run([sys.executable, str(SCRIPT), "mode"], input=json.dumps(state), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def carry(record, head):
    return subprocess.run([sys.executable, str(SCRIPT), "carry", head], input=json.dumps(record), capture_output=True, text=True)


def state(last, head, clean):
    return {"full": False, "last": last, "head": head, "has_verdict": True, "settled": 0,
            "count": 5, "max": 5, "incremental": True, "own": True, "blocking": False,
            "clean_merge": clean == "true", "answered": True}


RECORD = {"risk": "low", "complexity": "low", "blocking": False, "count": 5, "spent": 3.5,
          "reasons": ANSWERED_NO, "criteria": [{"id": "C1", "met": True}], "findings": []}


def test_c1_a_clean_merge_of_main_reuses_the_capped_verdict(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    ok(repo, "merge", "-q", "--no-edit", "main")
    head, base = ok(repo, "rev-parse", "HEAD"), ok(repo, "rev-parse", "main")
    assert clean_merges(repo, last, head, base) == "true"
    assert mode(state(last, head, "true")) == "reuse"
    # Two clean merges in a row are clean too.
    ok(repo, "checkout", "-q", "main")
    write(repo, "d.txt", "more\n")
    ok(repo, "commit", "-q", "-m", "main again")
    ok(repo, "checkout", "-q", "pr")
    ok(repo, "merge", "-q", "--no-edit", "main")
    head2, base2 = ok(repo, "rev-parse", "HEAD"), ok(repo, "rev-parse", "main")
    assert clean_merges(repo, last, head2, base2) == "true"
    # The verdict holds for the new head: the same record, stamped with it.
    r = carry({**RECORD, "sha": last}, head)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["sha"] == head and got["reused_from"] == last
    for key in ("risk", "complexity", "blocking", "count", "spent", "reasons", "criteria", "findings"):
        assert got[key] == RECORD[key], key


def test_c1_an_unanswered_record_or_no_fact_is_not_reused(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    ok(repo, "merge", "-q", "--no-edit", "main")
    head = ok(repo, "rev-parse", "HEAD")
    assert mode({**state(last, head, "true"), "answered": False}) == "capped"
    no_fact = state(last, head, "true")
    del no_fact["clean_merge"], no_fact["answered"]
    assert mode(no_fact) == "capped"
    # What git cannot answer is false: an unknown sha, a base the merge is not of.
    assert clean_merges(repo, last, "0" * 40, ok(repo, "rev-parse", "main")) == "false"
    assert clean_merges(repo, last, head, ok(repo, "rev-parse", f"{last}~1")) == "false"
    assert clean_merges(repo, last, last, ok(repo, "rev-parse", "main")) == "false"
    assert carry(None, head).returncode != 0 and carry(None, head).stdout == ""
