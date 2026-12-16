"""#1157: a PRD edited after its acceptance takes its old Spec off the body.

The `unseal` job's step runs as the runner runs it, with a fake central whose
receipts say the PRD changed (or not) and whose issue-schema.py is the real
one for `without-spec`; gh records what it would write."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from steps import ROOT, run, workflow  # noqa: E402

PRD = "### Problem\n\nThe audio goes silent.\n\n### Acceptance criteria\n\n- C1: Given x, when y, then z.\n- C5: Given a, when b, then c.\n"
SPEC = "\n### Spec: tests\n\n- C1 → tests/a.php\n"

GH = r'''
if [ "$1 $2" = "pr list" ]; then [ "${DX_OPEN_PR:-}" != FAIL ] || exit 1; printf '%s' "${DX_OPEN_PR:-}"; exit 0; fi
if [ "$1 $2" = "issue view" ]; then cat "$DX_NOW"; exit 0; fi
if [ "$1 $2" = "issue edit" ]; then
  for a in "$@"; do if [ "$prev" = --body-file ]; then cp "$a" "$DX_CALLS.body"; fi; prev=$a; done
fi
'''


def unseal(tmp_path, body, verdict, now=None, open_pr=""):
    central = tmp_path / "work" / ".dx-central" / "scripts"
    central.mkdir(parents=True)
    (central / "receipts.py").write_text(
        "import sys\nif sys.argv[1] == 'verify-prd':\n    print(%r); sys.exit(0 if %r != 'changed' else 1)\nprint('')\n" % (verdict, verdict))
    (central / "deciders.py").write_text("print('the maintainers')\n")
    (central / "issue-schema.py").write_text(
        "import runpy, sys\n"
        "if sys.argv[1:2] in (['without-spec'], ['--test']):\n"
        f"    sys.argv[0] = {str(ROOT / 'scripts/issue-schema.py')!r}; runpy.run_path(sys.argv[0], run_name='__main__')\n"
        "elif sys.argv[1] == 'g1': print('{}')\n"
        "elif sys.argv[1] == 'g1-labels': print('awaiting-acceptance'); print('accepted')\n"
        "else: print('C5 added')\n")
    (tmp_path / "now.md").write_text(body if now is None else now)
    step = workflow("issue-accepted.yml")["jobs"]["unseal"]["steps"][-1]
    ran = run(step, tmp_path, central=False, stubs={"gh": GH},
              env={"BODY_TEXT": body, "NUMBER": "435", "LABEL": "accepted", "SENDER": "someone", "GH_TOKEN": "x",
                   "DX_NOW": str(tmp_path / "now.md"), "DX_OPEN_PR": open_pr})
    assert ran.code == 0, ran.stderr
    written = Path(str(tmp_path / "calls.jsonl") + ".body")
    return ran, (written.read_text() if written.exists() else None)


def test_c1_an_edited_prd_loses_its_old_spec(tmp_path):
    assert "without-spec" in (ROOT / "scripts/issue-schema.py").read_text(), "nothing takes the Spec off"
    ran, written = unseal(tmp_path, PRD + SPEC, "changed")
    assert written == PRD, written
    assert "### Spec" not in written
    assert "writes a new one" in (ran.temp / "unseal.md").read_text()


def test_c2_a_prd_as_sealed_keeps_its_spec(tmp_path):
    ran, written = unseal(tmp_path, PRD + SPEC, "match")
    assert written is None
    assert not (ran.temp / "unseal.md").exists()


def test_c1_an_edited_prd_with_no_spec_is_not_rewritten(tmp_path):
    ran, written = unseal(tmp_path, PRD, "changed")
    assert written is None
    assert "writes a new one" not in (ran.temp / "unseal.md").read_text()


def test_c1_the_body_as_it_is_now_keeps_an_edit_since_the_event(tmp_path):
    later = PRD + "\n### Criticality\n\nNormal\n" + SPEC
    ran, written = unseal(tmp_path, PRD + SPEC, "changed", now=later)
    assert written == PRD + "\n### Criticality\n\nNormal\n", written


def test_an_open_autopilot_pull_request_keeps_its_spec(tmp_path):
    ran, written = unseal(tmp_path, PRD + SPEC, "changed", open_pr="fix/435-the-audio")
    assert written is None
    assert "writes a new one" not in (ran.temp / "unseal.md").read_text()


def test_open_pull_requests_that_cannot_be_read_keep_the_spec(tmp_path):
    ran, written = unseal(tmp_path, PRD + SPEC, "changed", open_pr="FAIL")
    assert written is None
