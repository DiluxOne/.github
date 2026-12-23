"""The family list's daily check (#1367 C5).

One job of org-drift.yml, every day: it proves the App can read the list and
that the list's repository is private, parses it with the pinned reader, and
checks that every repository it lists exists. A failure is written in the
private repository's own issue, never here: the public log and summary say
only that the check failed."""
import importlib.util
import io
import json
import re
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "families.py"

LIST = b"version: 1\nfamilies:\n  shop:\n    repos: [shop-api, shop-web]\n"


def families():
    assert SCRIPT.exists(), "scripts/families.py is missing"
    spec = importlib.util.spec_from_file_location("families_c5", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "daily"), "families.daily"
    return mod


def stand_in(private=True, listing=LIST, missing=()):
    """GitHub, as far as the check reads it: the list's repository, its file,
    and every other repository (absent when in MISSING)."""
    def opener(req, timeout=30):
        url = req.full_url
        def error(code):
            return urllib.error.HTTPError(url, code, "x", {}, io.BytesIO(b"{}"))
        if url.endswith("/repos/DiluxOne/.families"):
            return io.BytesIO(json.dumps({"full_name": "DiluxOne/.families", "private": private}).encode())
        if url.endswith("/repos/DiluxOne/.families/contents/families.yml"):
            if listing is None:
                raise error(404)
            return io.BytesIO(listing)
        m = re.search(r"/repos/DiluxOne/([^/]+)$", url)
        if m:
            if m.group(1) in missing:
                raise error(404)
            return io.BytesIO(json.dumps({"full_name": "DiluxOne/" + m.group(1), "private": False}).encode())
        raise error(500)
    return opener


def test_c5_a_private_list_that_reads_passes():
    ok, lines = families().daily("t", "t", "DiluxOne", opener=stand_in())
    assert ok is True, lines


def test_c5_a_list_in_a_public_repository_fails():
    ok, lines = families().daily("t", "t", "DiluxOne", opener=stand_in(private=False))
    assert ok is False
    assert any("not private" in l for l in lines), lines


def test_c5_a_list_that_cannot_be_read_fails():
    f = families()
    assert f.daily("t", "t", "DiluxOne", opener=stand_in(listing=None))[0] is False
    assert f.daily("", "t", "DiluxOne", opener=stand_in())[0] is False


def test_c5_a_list_the_reader_refuses_fails():
    bad = b"version: 1\nfamilies:\n  a:\n    repos: [x]\n  b:\n    repos: [x]\n"
    ok, lines = families().daily("t", "t", "DiluxOne", opener=stand_in(listing=bad))
    assert ok is False and any("duplicate-repo" in l for l in lines), lines


def test_c5_a_listed_repository_that_does_not_exist_fails():
    ok, lines = families().daily("t", "t", "DiluxOne", opener=stand_in(missing=("shop-web",)))
    assert ok is False and any("DiluxOne/shop-web" in l for l in lines), lines


def job():
    wf = (ROOT / ".github" / "workflows" / "org-drift.yml").read_text(encoding="utf-8")
    m = re.search(r"(?ms)^  families:\n(.*?)(?=^  [a-z-]+:\n|\Z)", wf)
    assert m, "org-drift.yml has no `families` job"
    return wf, m.group(1)


def test_c5_the_daily_job_is_in_org_drift_with_its_own_narrow_token():
    wf, text = job()
    assert "cron: '23 9 * * *'" in wf
    assert "permissions: {}" in text
    assert "needs: drift" in text and "needs.drift.outputs.go == 'true'" in text
    assert "repositories: .families" in text
    assert "families.py daily" in text
    # Every token of the job reads, but for the issues of the list's own repository.
    for write in re.findall(r"permission-[a-z-]+: write", text):
        assert write == "permission-issues: write", write
    for uses in re.findall(r"uses: (\S+)", text):
        assert re.search(r"@[0-9a-f]{40}$", uses), uses


def test_c5_the_family_token_is_minted_only_from_main():
    """A dispatch from another branch runs that branch's scripts: like the
    sync tokens of the same file, the job's tokens are minted from main alone."""
    _, text = job()
    cond = re.search(r"(?m)^    if: (.*)$", text)
    assert cond and "github.ref == 'refs/heads/main'" in cond.group(1), cond and cond.group(1)


def test_c5_a_failure_is_written_in_the_private_repository_only():
    _, text = job()
    assert '--repo "$OWNER/.families"' in text
    assert "GITHUB_STEP_SUMMARY" in text
    assert "the family check failed, see the private repository" in text
    # The report is never printed where the public reads it. The lines that
    # write into it are named one by one (a line's ending is not enough: a
    # `tee` before it would print it too); any other line that names it
    # prints nothing, or hands it to the private issue with --body-file.
    into = {
        """printf '\\n<sub>🤖 Daily family check · %s</sub>\\n' "$(date -u +%Y-%m-%d)" >> "$RUNNER_TEMP/families.md\"""",
        """{ echo; echo 'The check crashed:'; echo; head -c 20000 "$RUNNER_TEMP/families.err" | sed 's/^/    /'; } >> "$RUNNER_TEMP/families.md\"""",
    }
    for line in text.splitlines():
        if "families.md" in line and line.strip() not in into:
            assert not re.search(r"\b(cat|echo|tee|head|tail|sed|printf|less|more)\b", line) or "--body-file" in line, line


def test_c5_a_crash_is_quoted_whole_in_the_private_issue(tmp_path):
    # The crash's stderr goes into the report as an indented block: a line
    # of backticks in it cannot close a fence and spill into the issue's
    # markdown (the review of #1572).
    import subprocess
    import yaml
    data = yaml.safe_load((ROOT / ".github" / "workflows" / "org-drift.yml").read_text(encoding="utf-8"))
    run = next(s for s in data["jobs"]["families"]["steps"] if s.get("id") == "check")["run"]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "python3"
    fake.write_text("#!/bin/sh\necho 'report' > \"$RUNNER_TEMP/families.md\"\nprintf 'Traceback\\n```\\n# heading\\n' >&2\nexit 1\n")
    fake.chmod(0o755)
    out = tmp_path / "out"
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(out)}
    got = subprocess.run(["bash", "-c", run], env=env, capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    assert got.stdout == "" and got.stderr == "", (got.stdout, got.stderr)
    assert out.read_text() == "rc=1\n"
    report = (tmp_path / "families.md").read_text()
    assert report == "report\n\nThe check crashed:\n\n    Traceback\n    ```\n    # heading\n", report


def test_c5_the_metadata_token_holds_metadata_alone_and_names_no_repository():
    # The second token of the daily job covers every repository the App is
    # installed on, so it holds `metadata: read` and nothing else, and names
    # no repository: a listed name in `repositories:` would print a private
    # name in the public log of the action's inputs (the review of #1572).
    import yaml
    data = yaml.safe_load((ROOT / ".github" / "workflows" / "org-drift.yml").read_text(encoding="utf-8"))
    job = data["jobs"]["families"]
    assert "refs/heads/main" in job["if"]
    step = next(s for s in job["steps"] if s.get("id") == "repos")
    perms = {k: v for k, v in step["with"].items() if k.startswith("permission-")}
    assert perms == {"permission-metadata": "read"}, perms
    assert "repositories" not in step["with"]
