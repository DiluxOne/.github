"""#1442 C3: a release issue titled `Release next`.

Its version is the one the labels of what merged since the last tag give
(`next-version.py --json`'s `next`), worked out when the release pull
request is prepared; the `release` job then renames the issue `Release
X.Y.Z` as dilux-bot, and `judge` lets exactly that rename after the
acceptance through, so the publishing run finds the issue by its version.
Any other rename after the acceptance still un-approves it."""
import importlib.util
import json
import os
import subprocess
import sys

from steps import ROOT, run, step

# The same stand-ins as test_release_issue_waits.py's, kept here so this
# test reads nothing of another test file.
GH = """case "$*" in
  *collaborators/*/permission*) echo admin ;;
  *"/comments"*) echo "" ;;
  *"pr create"*) echo "https://github.com/o/r/pull/77" ;;
  *) echo "" ;;
esac"""


def api():
    """DX_API_FIXTURE for release issue #5 of o/r: nothing it waits for."""
    me = {"number": 5, "id": 1005, "state": "open", "labels": [{"name": "lane:release"}, {"name": "accepted"}], "milestone": None}
    return {"repos/o/r": {"private": False}, "repos/o/r/issues/5": me,
            "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": []}


def _central(tmp_path):
    """A `.dx-central` of this repository's scripts, but receipts.py and
    next-version.py, which record their calls (NEXT_FIXTURE is the latter's
    answer), in a work directory that is a git repository."""
    work = tmp_path / "work"
    scripts = work / ".dx-central" / "scripts"
    scripts.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    for f in (ROOT / "scripts").iterdir():
        if f.name not in ("receipts.py", "next-version.py"):
            (scripts / f.name).symlink_to(f)
    for p in ("policy", "kinds", "org.yml"):
        if (ROOT / p).exists():
            (work / ".dx-central" / p).symlink_to(ROOT / p)
    rec = ("import json, os, sys\n"
           "def sealed_depends(repo, number):\n    return None\n"
           "if __name__ == '__main__':\n"
           "    open(os.environ['DX_CALLS'], 'a').write(json.dumps([os.path.basename(sys.argv[0])] + sys.argv[1:]) + '\\n')\n")
    (scripts / "receipts.py").write_text(rec, encoding="utf-8")
    (scripts / "next-version.py").write_text(rec + "    print(os.environ.get('NEXT_FIXTURE') or '{}')\n", encoding="utf-8")

SCRIPT = ROOT / "scripts" / "release-issue.py"
sys.path.insert(0, str(ROOT / "scripts"))
import org  # noqa: E402

_spec = importlib.util.spec_from_file_location("release_issue_next", SCRIPT)
ri = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ri)

NEXT = {"last": "1.2.0", "next": "1.3.0", "bump": "minor", "pending": True}
CALLER = ("on: push\njobs:\n  release:\n    uses: DiluxOne/.github/.github/workflows/plugin-release-wp.yml@v5\n"
          "    with:\n      slug: my-plugin\n      version-constant: MY_VERSION\n")


def _repo(root):
    (root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (root / ".github" / "review-policy.yml").write_text("kind: wordpress-plugin\n", encoding="utf-8")
    (root / ".github" / "workflows" / "release.yml").write_text(CALLER, encoding="utf-8")


def _plan(tmp_path, title, nxt):
    root = tmp_path / "repo"
    _repo(root)
    nf = tmp_path / "next.json"
    nf.write_text(json.dumps(nxt), encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "plan"], capture_output=True, text=True,
                         env=dict(os.environ, ROOT=str(root), NEXT_JSON=str(nf), TITLE=title, NUMBER="7", CENTRAL_PATH=".dx-central"))
    return out.returncode, json.loads(out.stdout or "{}")


def test_c3_release_next_takes_the_version_of_what_merged(tmp_path):
    rc, p = _plan(tmp_path, "Release next", NEXT)
    assert rc == 0, p
    assert (p["version"], p["branch"], p["title"]) == ("1.3.0", "chore/7-release-1-3-0", "chore(release): 1.3.0")
    assert p["rename"] == "Release 1.3.0"
    assert "1.3.0" in p["argv"]


def test_c3_release_next_with_nothing_pending_is_no_release(tmp_path):
    rc, p = _plan(tmp_path, "Release next", dict(NEXT, pending=False))
    assert rc == 1 and p["ok"] is False
    assert "nothing merged since 1.2.0" in p["why"]


def test_c3_a_numbered_title_is_not_renamed(tmp_path):
    rc, p = _plan(tmp_path, "Release 1.3.0", NEXT)
    assert rc == 0 and not p.get("rename")


def _node(*renames, title="Release 1.3.0"):
    events = [{"__typename": "LabeledEvent", "createdAt": "2026-10-02T10:00:00Z", "label": {"name": "accepted"},
               "actor": {"__typename": "User", "login": "boss"}}]
    for i, (was, now, who, kind) in enumerate(renames):
        events.append({"__typename": "RenamedTitleEvent", "createdAt": f"2026-10-02T1{i + 1}:00:00Z",
                       "previousTitle": was, "currentTitle": now, "actor": {"__typename": kind, "login": who}})
    return {"number": 5, "title": title, "state": "OPEN", "stateReason": None,
            "labels": {"nodes": [{"name": "lane:release"}, {"name": "accepted"}]}, "timelineItems": {"nodes": events}}


def test_c3_judge_lets_the_bots_rename_of_release_next_through():
    ok, _, by, _ = ri.judge(_node(("Release next", "Release 1.3.0", org.APP, "Bot")), "accepted")
    assert (ok, by) == (True, "boss")


def test_c3_judge_refuses_any_other_rename():
    refused = [
        _node(("Release next", "Release 1.3.0", "eve", "User")),            # by a person
        _node(("Release next", "Release 1.3.0", "other-bot", "Bot")),       # by another bot
        _node(("Release 1.2.0", "Release 1.3.0", org.APP, "Bot")),          # not from `Release next`
        _node(("Release next", "Release soon", org.APP, "Bot"), title="Release soon"),  # not to a version
        _node(("Release next", "Release 1.3.0", org.APP, "Bot"),            # a second rename
              ("Release 1.3.0", "Release next", org.APP, "Bot"), title="Release next"),
    ]
    assert [ri.judge(n, "accepted")[0] for n in refused] == [False] * len(refused)


def test_c3_verify_finds_the_renamed_issue_by_its_version():
    answer = {"data": {"repository": {"issues": {"nodes": [_node(("Release next", "Release 1.3.0", org.APP, "Bot"))]}}}}
    got = ri.verify(answer, "1.3.0", "accepted", lambda who: "admin", "confirm")
    assert got["ok"] and got["by"] == "boss"


def test_c3_the_job_renames_the_issue_to_its_version(tmp_path):
    _central(tmp_path)
    work = tmp_path / "work"
    _repo(work)
    subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    # The kind's command and the signed push stand in: one changes a file.
    scripts = work / ".dx-central" / "scripts"
    for name, body in (("release-markers.sh", 'echo "$5" > VERSION\n'), ("api-commit.py", "")):
        (scripts / name).unlink()
        (scripts / name).write_text(body, encoding="utf-8")
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(api()), encoding="utf-8")
    s = step("issue-accepted.yml", "Open it, or say why not", job="release")
    ran = run(s, tmp_path, central=False, stubs={"gh": GH},
              env={"NUMBER": "5", "TITLE": "Release next", "BASE": "main", "DX_AUTOPILOT": "", "SENDER": "boss",
                   "PLANNED": "false", "CONTINUED": "false", "LABEL": "accepted", "DX_API_FIXTURE": str(fx),
                   "NEXT_FIXTURE": json.dumps(NEXT), "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]", "DX_BOT_ID": "1"})
    assert ran.code == 0, ran.stdout + ran.stderr
    gh = ran.of("gh")
    assert [c for c in gh if c[:2] == ["pr", "create"]], gh
    assert ["issue", "edit", "5", "--repo", "o/r", "--title", "Release 1.3.0"] in gh
    said = " ".join(" ".join(c) for c in gh if "comment" in c or any("body=" in a for a in c))
    assert "1.3.0" in said
