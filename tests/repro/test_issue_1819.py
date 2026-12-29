"""#1819: an accepted issue with `expedite` whose Spec names the whole of a
core file waits for an open autopilot pull request that changes one function
of it. Another accepted issue, without `expedite`, whose Spec names another
function of the same file must not start ahead of it: it waits for the
expedited one (C1).

autopilot-sweep.yml's step "Bring each one in step" with gh stood in."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "workflows"))

from accepted_fx import graphql_case, person_issue, search_arm, seal, write_issues  # noqa: E402

FILE = "scripts/autopilot.py"
DIFF = (f"diff --git a/{FILE} b/{FILE}\n--- a/{FILE}\n+++ b/{FILE}\n"
        "@@ -10,3 +10,3 @@ def core_busy(spec_files, core, others):\n     keep\n-    old\n+    new\n     keep\n")


def spec(*entries):
    return "### Spec: files\n\n" + "\n".join(entries) + "\n\n### Spec: tests\n\n- C1 → tests/test_x.py\n"


def test_c1_an_issue_without_expedite_does_not_start_ahead_of_an_expedited_one_that_waits_for_the_core(tmp_path):
    fx = tmp_path / "fx"
    fx.mkdir()
    (tmp_path / ".dx-central").symlink_to(ROOT)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    log.write_text("")
    # #9: expedited, its Spec names the whole file. #7: not, its Spec names
    # another function of it. Open pull request #50 (of issue #3) changes
    # core_busy only.
    specs = {7: spec(f"{FILE}::core_comment"), 9: spec(FILE)}
    for n, text in specs.items():
        seal(fx, n)
        (tmp_path / f"spec-{n}.md").write_text(text, encoding="utf-8")
    (tmp_path / "prs.json").write_text(json.dumps([{
        "number": 50, "isDraft": False, "files": [{"path": FILE}], "closingIssuesReferences": [{"number": 3}],
        "author": {"login": "dilux-bot"}}]), encoding="utf-8")
    (tmp_path / "pr.diff").write_text(DIFF, encoding="utf-8")
    (bin_dir / "gh").write_text(
        "#!/bin/bash\n"
        f'echo "gh $*" >> "{log}"\n'
        'case "$*" in\n'
        "  'search prs'*) ;;\n"
        "  'search issues'*'--label expedite '*) echo o/r 9 ;;\n"
        f"  'pr list'*) cat \"{tmp_path}/prs.json\" ;;\n"
        f"  'pr diff 50'*) cat \"{tmp_path}/pr.diff\" ;;\n"
        "  'issue view 3 '*) echo '{\"body\": \"body\"}' ;;\n"
        + graphql_case(write_issues(tmp_path, {n: person_issue(n) for n in (7, 9)}))
        + search_arm([9, 7], when="'label:\"accepted\"'") + search_arm() +
        f"  'issue view '*'--json body'*) cat \"{tmp_path}/spec-$3.md\" ;;\n"
        "esac\n", encoding="utf-8")
    (bin_dir / "gh").chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path), GITHUB_REPOSITORY="o/r",
               RECEIPTS_FIXTURE=str(fx), OWNER="o", REPO="o/r", DX_BOT_APP="dilux-bot", DX_BOT_LOGIN="dilux-bot[bot]")
    env.pop("DX_IO", None)
    for n in (7, 9):
        done = subprocess.run(["python3", str(ROOT / "scripts/receipts.py"), "state", "set", "core_wait=50"],
                              env=dict(env, NUMBER=str(n)), capture_output=True, text=True, timeout=60, cwd=tmp_path)
        assert done.returncode == 0, done.stdout + done.stderr

    steps = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))["jobs"]["sweep"]["steps"]
    run = next(s for s in steps if s.get("name") == "Bring each one in step")["run"]
    done = subprocess.run(["bash", "-c", run], env=env, capture_output=True, text=True, timeout=120, cwd=tmp_path)
    out = done.stdout + done.stderr
    # The sweep itself must have run, and the expedited issue still waits for #50.
    assert "o/r#9: still waits for #50" in out, out
    started = re.findall(r"gh issue edit (\d+) --repo o/r --add-label autopilot:continue", log.read_text())
    assert started == [], out
    assert "o/r#7: still waits, #9 goes first" in out, out
