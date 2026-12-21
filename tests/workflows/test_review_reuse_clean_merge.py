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
    repo.mkdir(parents=True)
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
    # What the command does not answer is neither true nor false: the
    # caller's assertion on the answer fails.
    return r.stdout.strip() if r.returncode == 0 else f"no answer ({r.returncode})"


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


def autonomy():
    import importlib.util
    spec = importlib.util.spec_from_file_location("autonomy", ROOT / "scripts/autonomy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def g7_reads(comment, head):
    """The record auto-merge.yml's G7 step reads at HEAD, with its own
    marker and its own `select(.sha == $head)` filter."""
    import re
    flow = (ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8")
    assert "jq -c --arg head \"$HEAD\" 'select(.sha == $head)' > \"$RUNNER_TEMP/review-record.json\"" in flow
    found = re.findall(r"<!-- dx-review-record (.*)(?= -->)", comment)
    r = subprocess.run(["jq", "-c", "--arg", "head", head, "select(.sha == $head)"], input=found[-1] if found else "",
                       capture_output=True, text=True)
    return json.loads(r.stdout) if r.stdout.strip() else None


def restamp(comment, record, line):
    r = subprocess.run([sys.executable, str(SCRIPT), "restamp", record, line], input=comment, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.rstrip("\n")


def test_c2_the_carried_all_no_verdict_leaves_g7_no_reason_for_a_person(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    ok(repo, "merge", "-q", "--no-edit", "main")
    head = ok(repo, "rev-parse", "HEAD")
    reviewed = {**RECORD, "sha": last}
    comment = f"<!-- dx-review -->\n### Claude review\n<!-- dx-review-record {json.dumps(reviewed)} -->"
    # Before: G7 reads no record at the new head, so it waits for a person.
    assert g7_reads(comment, head) is None
    carried = carry(reviewed, head)
    assert carried.returncode == 0, carried.stderr
    now = restamp(comment, carried.stdout.strip(), f"> 🔁 The verdict of `{last[:7]}` carried to `{head[:7]}`.")
    assert now.startswith("<!-- dx-review -->\n> 🔁 The verdict of")
    record = g7_reads(now, head)
    assert record is not None and record["reused_from"] == last
    assert autonomy().review_reasons(record) == []
    # A reason the review answered `yes` still goes to a person.
    yes = {**reviewed, "reasons": {**ANSWERED_NO, "rules": {"answer": "yes", "why": "x"}}}
    assert [r[0] for r in autonomy().review_reasons(json.loads(carry(yes, head).stdout))] == ["Rules"]


BOT = "dilux-bot[bot]"


def run_scope(tmp_path, repo, last, head, base, record):
    """claude-review.yml's scope step as written, gh stood in, on REPO."""
    import yaml
    job = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    run = next(s for s in job["steps"] if s.get("id") == "scope")["run"]
    rec = {**record, "sha": last}
    comments = [{"user": {"login": BOT}, "body": f"<!-- dx-review -->\nSummary\n<!-- dx-review-record {json.dumps(rec)} -->"}]
    (tmp_path / "comments.json").write_text(json.dumps(comments))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "gh").write_text(
        "#!/bin/bash\n"
        'case "$*" in\n'
        "  *'pr view'*author*) echo true ;;\n"
        "  *'pr view'*labels*) echo false ;;\n"
        f"  *'/comments'*) cat '{tmp_path}/comments.json' ;;\n"
        "esac\n")
    (bin_dir / "gh").chmod(0o755)
    out = tmp_path / "out"
    out.write_text("")
    if not (repo / ".dx-central").exists():
        (repo / ".dx-central").symlink_to(ROOT)
    env = dict(GIT_ENV, PATH=f"{bin_dir}:{os.environ['PATH']}", GITHUB_OUTPUT=str(out), GITHUB_REPOSITORY="o/r", RUNNER_TEMP=str(tmp_path),
               GITHUB_RUN_ID="1", GH_TOKEN="x", BOT=BOT, PR="9", HEAD=head, BASE=base, ACTION="synchronize", FLOOR="low", MAX_AUTO="5",
               MODEL="m", EFFORT="low")
    r = subprocess.run(["bash", "-c", run], cwd=repo, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    return dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)


def test_c1_c2_the_scope_step_reuses_a_capped_verdict_after_a_clean_merge(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    ok(repo, "merge", "-q", "--no-edit", "main")
    head, base = ok(repo, "rev-parse", "HEAD"), ok(repo, "rev-parse", "main")
    assert run_scope(tmp_path, repo, last, head, base, RECORD)["mode"] == "reuse"


def test_c2_the_verdict_step_carries_the_record_on_a_reuse_at_a_new_head():
    import yaml
    job = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    found = [s["run"] for s in job["steps"] if "review-count.py carry" in (s.get("run") or "")]
    assert len(found) == 1, "no step of the review carries the record to a new head"
    run = found[0]
    assert 'review-count.py carry "$SHA" < "$previous"' in run
    assert "review-count.py restamp" in run and '[ "$LAST" != "$SHA" ]' in run


def test_c3_a_commit_of_its_own_is_capped_as_today(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    write(repo, "b.txt", "mine, changed\n")
    ok(repo, "commit", "-q", "-m", "fix: mine again")
    head, base = ok(repo, "rev-parse", "HEAD"), ok(repo, "rev-parse", "main")
    assert clean_merges(repo, last, head, base) == "false"
    assert mode(state(last, head, "false")) == "capped"
    assert run_scope(tmp_path, repo, last, head, base, RECORD)["mode"] == "capped"
    # A commit of its own and then a clean merge of main: still not clean.
    ok(repo, "merge", "-q", "--no-edit", "main")
    head2 = ok(repo, "rev-parse", "HEAD")
    assert clean_merges(repo, last, head2, base) == "false"
    assert mode(state(last, head2, "false")) == "capped"
    # A clean merge, then a commit of its own on top: not clean either.
    repo2, last2 = repo_with_reviewed_head(tmp_path / "two")
    ok(repo2, "merge", "-q", "--no-edit", "main")
    write(repo2, "e.txt", "after the merge\n")
    ok(repo2, "commit", "-q", "-m", "feat: more")
    assert clean_merges(repo2, last2, ok(repo2, "rev-parse", "HEAD"), ok(repo2, "rev-parse", "main")) == "false"


def test_c3_a_commit_of_its_own_hidden_on_a_merges_second_side_is_not_clean(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    # A side branch off main with a commit that is not main's, merged in.
    ok(repo, "checkout", "-q", "-b", "side", "main")
    write(repo, "f.txt", "not main's\n")
    ok(repo, "commit", "-q", "-m", "side")
    ok(repo, "checkout", "-q", "pr")
    ok(repo, "merge", "-q", "--no-edit", "side")
    head = ok(repo, "rev-parse", "HEAD")
    assert clean_merges(repo, last, head, ok(repo, "rev-parse", "main")) == "false"


def test_c4_a_merge_whose_conflicts_were_resolved_is_not_reused(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    ok(repo, "checkout", "-q", "main")
    write(repo, "a.txt", "one\nmain's two\nthree\n")
    ok(repo, "commit", "-q", "-m", "main edits a")
    ok(repo, "checkout", "-q", "pr")
    write(repo, "a.txt", "one\nmy two\nthree\n")
    ok(repo, "commit", "-q", "-m", "fix: my a")
    last = ok(repo, "rev-parse", "HEAD")
    assert git(repo, "merge", "-q", "--no-edit", "main").returncode != 0
    # Resolved by hand (or by a round): the result is neither side.
    write(repo, "a.txt", "one\nboth twos\nthree\n")
    ok(repo, "commit", "-q", "--no-edit")
    head, base = ok(repo, "rev-parse", "HEAD"), ok(repo, "rev-parse", "main")
    assert len(ok(repo, "rev-list", "--parents", "-n", "1", head).split()) == 3
    assert clean_merges(repo, last, head, base) == "false"
    assert mode(state(last, head, "false")) != "reuse"
    assert run_scope(tmp_path, repo, last, head, base, RECORD)["mode"] != "reuse"


def test_c4_a_clean_merge_whose_tree_was_amended_is_not_reused(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    ok(repo, "merge", "-q", "--no-edit", "main")
    write(repo, "b.txt", "slipped into the merge\n")
    ok(repo, "commit", "-q", "--amend", "--no-edit")
    head, base = ok(repo, "rev-parse", "HEAD"), ok(repo, "rev-parse", "main")
    assert len(ok(repo, "rev-list", "--parents", "-n", "1", head).split()) == 3
    assert clean_merges(repo, last, head, base) == "false"
    assert mode(state(last, head, "false")) != "reuse"
