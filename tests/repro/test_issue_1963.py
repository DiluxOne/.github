"""#1963: Dependabot's bump of an npm dependency that only `package-lock.json`
names (`dependency-type: indirect`) has no `update-type` in its signed commit,
so the merge decision always asked a person ("its update type could not be
read"). The type is to be worked out from the commit's `dependency-version`
and the version the lock had at the pull request's base: 11.0.12 to 11.0.31
is a patch and merges on its evidence; 10.2.0 to 11.0.31 is a major and a
person's.

The test runs auto-merge.yml's real step "A Dependabot pull request" with the
real `autopilot.py dependabot-decide`, `gh` and `git` stood in."""
import json
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
from steps import run, steps_of  # noqa: E402

PRODUCT = "DiluxOne/a-product"
BOT, DEPENDABOT = "dilux-bot[bot]", "dependabot[bot]"
HEAD, BASE = "c" * 40, "d" * 40
AUTOPILOT_PY = ROOT / "scripts" / "autopilot.py"
FILES = ["package-lock.json"]
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
REVIEW = {"sha": HEAD, "blocking": False, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}

# The organisation's scripts the step calls, stood in, but autopilot.py's own decision.
FAKE = f"""import json, os, subprocess, sys
name = os.path.basename(__file__)
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([name, *sys.argv[1:], "WHY=" + os.environ.get("WHY", "")]) + "\\n")
if name == "autopilot.py":
    sys.exit(subprocess.run([sys.executable, {str(AUTOPILOT_PY)!r}, *sys.argv[1:]]).returncode)
if name == "no-widening.py":
    sys.exit(0)
"""

YQ = ('case "$*" in\n'
      f"  -o=json*) {shlex.quote(sys.executable)} -c 'import json, sys, yaml; print(json.dumps(yaml.safe_load("
      "sys.stdin if sys.argv[1] == \"-\" else open(sys.argv[1], encoding=\"utf-8\")), default=str))' \"$3\" ;;\n"
      "  *has*) echo true ;;\n  *) echo ;;\nesac")


def lock(version, extra=None):
    """A package-lock.json whose installed minimatch is at VERSION."""
    packages = {"": {"name": "p", "version": "1.0.0"}, "node_modules/minimatch": {"version": version, "dev": True}, **(extra or {})}
    return json.dumps({"name": "p", "lockfileVersion": 3, "packages": packages})


def commit():
    rows = ('- dependency-name: minimatch\n  dependency-version: 11.0.31\n  dependency-type: indirect\n')
    message = f"build(deps-dev): bump minimatch\n\nBumps minimatch.\n\n---\nupdated-dependencies:\n{rows}...\n\nSigned-off-by: dependabot[bot] <support@github.com>"
    return {"sha": HEAD, "author": {"login": DEPENDABOT}, "committer": {"login": "web-flow"},
            "commit": {"message": message, "verification": {"verified": True, "reason": "valid"}}}


def gh(lock_file):
    q = 'q=.; prev=""; for a in "$@"; do [ "$prev" = --jq ] && q=$a; prev=$a; done\n'
    give = lambda v: f"printf '%s' {shlex.quote(json.dumps(v))} | jq -r \"$q\""
    comments = [{"user": {"login": BOT}, "body": f"<!-- dx-review -->\nx\n<!-- dx-review-record {json.dumps(REVIEW)} -->"}]
    checks = {"check_runs": [{"name": "CI", "status": "completed", "conclusion": "success", "id": 1, "check_suite": {"id": 5}}]}
    rules = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "CI"}]}}]
    return (q + 'case "$*" in\n'
            f"  *package-lock.json*) cat {shlex.quote(str(lock_file))} ;;\n"
            f"  *'/pulls/9/commits'*) {give([commit()])} ;;\n"
            f"  *'/activity?'*) {give([{'after': HEAD, 'actor': {'login': DEPENDABOT}}])} ;;\n"
            f"  *'/pulls/9/files'*) {give([{'filename': f} for f in FILES])} ;;\n"
            f"  *'/issues/9/comments'*) {give(comments)} ;;\n"
            f"  *'/issues/9 '*) {give({'labels': [{'name': 'dependencies'}]})} ;;\n"
            f"  *'/check-runs'*) {give(checks)} ;;\n"
            f"  *'/rules/branches/'*) {give(rules)} ;;\n"
            f"  *'/actions/runs'*) {give({'workflow_runs': []})} ;;\n"
            "  *'/contents/'*) echo 'HTTP 404: Not Found' >&2; exit 1 ;;\n"
            "esac")


def decision(tmp_path, base_lock):
    """auto-merge.yml's decision on the Dependabot pull request, run."""
    s = next(s for _, s in steps_of("auto-merge.yml", "decide") if s.get("id") == "dependabot")
    scripts = tmp_path / "temp" / "central" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("autopilot.py", "receipts.py", "merge-method.py", "credits.py", "no-widening.py", "surface.py"):
        (scripts / name).write_text(FAKE, encoding="utf-8")
    lock_file = tmp_path / "base-package-lock.json"
    lock_file.write_text(base_lock, encoding="utf-8")
    # `git show <base>:package-lock.json` gives the same lock, should the step read it from git objects.
    git = f'case "$1" in clone) mkdir -p "${{@: -1}}" ;; show|cat-file) cat {shlex.quote(str(lock_file))} ;; esac'
    ran = run(s, tmp_path, central=False,
              stubs={"gh": gh(lock_file), "git": git, "sleep": ":", "yq": YQ},
              env={"GITHUB_REPOSITORY": PRODUCT, "DX_BOT_LOGIN": BOT, "PR": "9", "HEAD": HEAD, "BASE": BASE, "BASE_REF": "main",
                   "HEAD_REF": "dependabot/npm_and_yarn/minimatch-11.0.31", "TITLE": "build(deps-dev): bump minimatch", "GH_TOKEN": "t",
                   "CHECKS_TOKEN": "t", "DX_AUTOPILOT": "", "SWITCH": "true", "TRUSTED": "true", "BLOCKING": "false",
                   "DESCRIPTION_OK": "true", "DESCRIPTION_MISMATCH": "false"})
    assert ran.code == 0, ran.stdout + ran.stderr
    merges = [c for c in ran.of("merge-method.py") if c[0] == "merge"]
    persons = [c[1][len("WHY="):] for c in ran.of("merge-method.py") if c[0] == "person"]
    return merges, persons


def test_an_indirect_npm_patch_bump_with_no_update_type_merges_on_its_evidence(tmp_path):
    merges, persons = decision(tmp_path, lock("11.0.12"))
    assert persons == [], f"a person is asked: {persons}"
    assert len(merges) == 1


def test_an_indirect_npm_bump_from_another_major_is_a_major_a_person_merges(tmp_path):
    merges, persons = decision(tmp_path, lock("10.2.0"))
    assert merges == []
    assert len(persons) == 1 and "major" in persons[0] and "could not be read" not in persons[0], persons
