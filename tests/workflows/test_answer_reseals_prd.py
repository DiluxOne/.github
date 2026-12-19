"""#1347 C5: a maintainer's answer to the engine's question on an accepted
issue is written into the PRD (one bullet at the end of its Scope, word for
word, choice 2A) and the new text is sealed before the body is edited, so
the acceptance stays: the `unseal` job that runs on that edit reads the PRD
as the one sealed.

Driven through issue-accepted.yml's steps with a stub `gh`, the receipts
branch and who decides read from fixtures."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

from steps import ROOT, run, step

WF = "issue-accepted.yml"
PRD = ("### Problem\n\nThe board does not say who owns a file.\n\n### Scope\n\n- Show each file's owner on the board.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a file with an owner, when the board is built, then it shows that owner.\n\n### Criticality\n\nNormal\n")
URL = "https://github.com/o/r/issues/5#issuecomment-30"
ANSWER = "The owner is the first code owner in CODEOWNERS.\n\n🤖 AI-assisted · Claude Opus 5.5 (Anthropic)"


def receipts():
    spec = importlib.util.spec_from_file_location("receipts_c5", ROOT / "scripts" / "receipts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def setup(tmp_path, login="boss"):
    """#5, accepted and sealed; the engine asked on it, and LOGIN answers."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    fx = tmp_path / "receipts"
    (fx / "issues" / "5").mkdir(parents=True)
    sealed = receipts().seal(5, PRD, "boss", "abc", "2026-01-01T00:00:00Z")
    (fx / "issues" / "5" / "prd-2026-01-01T00:00:00Z.json").write_text(json.dumps(sealed), encoding="utf-8")
    body = tmp_path / "body.md"
    body.write_text(PRD, encoding="utf-8")
    comments = [{"id": 10, "login": "dilux-bot[bot]", "type": "Bot", "body": "<!-- dx-autopilot-stop -->\nWhere is a file's owner recorded?", "created_at": "2026-01-02T00:00:00Z"},
                {"id": 30, "login": login, "type": "User", "body": ANSWER, "created_at": "2026-01-03T00:00:00Z"}]
    (tmp_path / "comments.json").write_text(json.dumps(comments), encoding="utf-8")
    deciders, org = tmp_path / "deciders.json", tmp_path / "org.yml"
    deciders.write_text(json.dumps({"roles": {"boss": "admin", "mallory": "read"}, "codeowners": None, "files": []}), encoding="utf-8")
    org.write_text("{}\n", encoding="utf-8")
    gh = r"""
case "$*" in
  *"/comments --paginate"*) cat "$DX_COMMENTS" ;;
  "api repos/o/r/issues/5 --jq .body // \"\"") cat "$DX_BODY" ;;
  "issue edit 5 --repo o/r --body-file "*) cp "${@: -1}" "$DX_EDITED" ;;
esac
"""
    env = {"GH_TOKEN": "t", "NUMBER": "5", "LOGIN": login, "COMMENT_ID": "30", "COMMENT_URL": URL, "COMMENT_BODY": ANSWER,
           "DX_BOT_APP": "dilux-bot", "DX_COMMENTS": str(tmp_path / "comments.json"), "DX_BODY": str(body),
           "DX_EDITED": str(tmp_path / "edited.md"), "RECEIPTS_FIXTURE": str(fx), "ISSUE_TYPE": "Feature",
           "DECIDERS_FIXTURE": str(deciders), "DX_ORG_YML": str(org), "DX_REPOS_YML": str(org)}
    return gh, env, fx


def seals(fx):
    return sorted(p.name for p in (Path(fx) / "issues" / "5").glob("prd-*.json"))


def test_the_answer_is_written_into_the_prd_and_sealed(tmp_path):
    gh, env, fx = setup(tmp_path)
    ran = run(step(WF, "answer", job="answer"), tmp_path, stubs={"gh": gh}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    edited = (tmp_path / "edited.md").read_text(encoding="utf-8")
    assert f"- Answered by @boss ({URL}): The owner is the first code owner in CODEOWNERS." in edited
    assert "AI-assisted" not in edited
    # Sealed before the body was edited: the newest seal is the new text's.
    names = seals(fx)
    assert len(names) == 2, names
    new = json.loads((Path(fx) / "issues" / "5" / names[-1]).read_text(encoding="utf-8"))
    r = receipts()
    assert (new["how"], new["accepted_by"], new["answer"], new["prd_sha256"]) == ("answer", "boss", URL, r.prd_hash(edited))
    order = [c[:2] for c in ran.of("gh")]
    assert ["issue", "edit"] in order
    # The edit's own `unseal` run reads the PRD as sealed: the acceptance stays.
    un = run(step(WF, "Take the acceptance off and say what changed", job="unseal"), tmp_path / "unseal", stubs={"gh": ""},
             env={**env, "BODY_TEXT": edited, "LABEL": "accepted", "SENDER": "dilux-bot[bot]"})
    assert un.code == 0, un.stdout + un.stderr
    assert "the acceptance stands" in un.stdout
    assert not any("--remove-label" in c for c in un.of("gh"))


def test_an_answer_on_a_maintainers_own_bug_keeps_its_acceptance(tmp_path):
    """A maintainer's own Bug (#564) is accepted by its `own-bug` seal only
    (the bot added `accepted`): the answer's seal keeps it, so receipts.py
    own-bug, which the autopilot and the pull request gate's own_bug run,
    still reads it accepted."""
    gh, env, fx = setup(tmp_path, login="carol")
    r = receipts()
    first = r.seal(5, PRD, "boss", "abc", "2026-01-01T00:00:00Z", r.OWN_BUG)
    (Path(fx) / "issues" / "5" / "prd-2026-01-01T00:00:00Z.json").write_text(json.dumps(first), encoding="utf-8")
    Path(env["DECIDERS_FIXTURE"]).write_text(json.dumps({"roles": {"boss": "admin", "carol": "maintain"}, "codeowners": None, "files": []}), encoding="utf-8")
    ran = run(step(WF, "answer", job="answer"), tmp_path, stubs={"gh": gh}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    edited = (tmp_path / "edited.md").read_text(encoding="utf-8")
    names = seals(fx)
    assert len(names) == 2, names
    new = json.loads((Path(fx) / "issues" / "5" / names[-1]).read_text(encoding="utf-8"))
    assert (new["how"], new["accepted_by"], new["answered_by"], new["answer"]) == ("own-bug", "boss", "carol", URL)
    assert r.own_bug_accepted(new, edited, "boss")
    body = tmp_path / "edited.md"
    base = {**os.environ, "RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "o/r", "NUMBER": "5", "BODY": str(body)}
    got = subprocess.run(["python3", str(ROOT / "scripts" / "receipts.py"), "own-bug"], env={**base, "AUTHOR": "boss"},
                         capture_output=True, text=True)
    # What the pull request gate's own_bug (scripts/issue-gate.sh) runs.
    assert (got.returncode, got.stdout.strip()) == (0, "yes"), got.stderr


def test_a_failed_body_edit_puts_the_seal_it_replaced_back(tmp_path):
    """The answer is sealed before the body is edited: when GitHub refuses
    the edit three times, the seal it replaced is written again, so the
    body's PRD reads `match` and the acceptance stands as it was, and the
    issue says the answer is not in it."""
    gh, env, fx = setup(tmp_path)
    gh = gh.replace('"issue edit 5 --repo o/r --body-file "*) cp "${@: -1}" "$DX_EDITED" ;;', '"issue edit 5 --repo o/r --body-file "*) exit 1 ;;')
    ran = run(step(WF, "answer", job="answer"), tmp_path, stubs={"gh": gh, "sleep": ""}, env=env)
    assert ran.code == 1, ran.stdout + ran.stderr
    assert sum(1 for c in ran.of("gh") if c[:2] == ["issue", "edit"]) == 3
    assert not (tmp_path / "edited.md").exists()
    names = seals(fx)
    assert len(names) == 3, names
    back = json.loads((Path(fx) / "issues" / "5" / names[-1]).read_text(encoding="utf-8"))
    assert (back.get("how"), back["accepted_by"], back["restored"]) == (None, "boss", "2026-01-01T00:00:00Z")
    base = {**os.environ, "RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "o/r", "NUMBER": "5", "BODY": env["DX_BODY"]}
    got = subprocess.run(["python3", str(ROOT / "scripts" / "receipts.py"), "verify-prd"], env=base, capture_output=True, text=True)
    assert got.stdout.strip() == "match", got.stdout + got.stderr
    said = [c for c in ran.of("gh") if c[:2] == ["issue", "comment"]]
    assert len(said) == 1 and "was not written into the accepted PRD" in said[0][-1]
    assert "sealed again as it was" in said[0][-1]
