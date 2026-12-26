"""The family gate before the autopilot starts (#1367 C4).

A repository whose AGENTS.md has a family section (`## Repo family`) expects
the organisation's list: with none found, its work waits and says why; a
read that fails waits too, and is asked again on the next sweep. One with no
section starts on its own rules, and no token for the list is minted."""
import importlib.util
import io
import json
import re
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"

GOOD = ("### Problem\n\nIt breaks.\n\n### Scope\n\n- Fix it.\n\n### Out of scope\n\nNothing.\n\n"
        "### Acceptance criteria\n\nC1: Given a, when b, then c.\n\n### Criticality\n\nNormal\n")

SECTION = """# AGENTS.md

Rules.

## Repo family

| Field | Value |
|---|---|
| Family | shop |
| Provides | REST API /api/v1 |
"""


def load(name, file):
    path = SCRIPTS / file
    assert path.exists(), f"scripts/{file} is missing"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def families():
    mod = load("families_c4", "families.py")
    for name in ("section", "fetch", "gate"):
        assert hasattr(mod, name), f"families.{name}"
    return mod


def opener_of(status=200, body=b"", error=None):
    seen = []

    def opener(req, timeout=30):
        seen.append(req)
        if error is not None:
            raise error
        if status != 200:
            raise urllib.error.HTTPError(req.full_url, status, "x", {}, io.BytesIO(b"{}"))
        return io.BytesIO(body)
    return opener, seen


def test_c4_the_section_is_the_repo_family_heading():
    f = families()
    assert f.section(SECTION) is True
    assert f.section("# AGENTS.md\n\nRules.\n\n## Something else\n") is False
    assert f.section("") is False
    # A heading quoted in a code block is not the section.
    assert f.section("# A\n\n```markdown\n## Repo family\n```\n") is False


def test_c4_absent_is_not_a_failed_read():
    f = families()
    op, seen = opener_of(404)
    assert f.fetch("tok", "DiluxOne", opener=op)[0] == "absent"
    assert "/repos/DiluxOne/.families/contents/families.yml" in seen[0].full_url
    assert f.fetch("tok", "DiluxOne", opener=opener_of(500)[0])[0] == "failed"
    assert f.fetch("tok", "DiluxOne", opener=opener_of(error=urllib.error.URLError("down"))[0])[0] == "failed"
    assert f.fetch("tok", "DiluxOne", opener=opener_of(error=TimeoutError())[0])[0] == "failed"
    assert f.fetch("", "DiluxOne", opener=opener_of(200, b"x")[0])[0] == "failed"
    got = f.fetch("tok", "DiluxOne", opener=opener_of(200, b"version: 1\n")[0])
    assert got == ("found", "version: 1\n")


def test_c4_no_section_starts():
    f = families()
    for result in (("absent", ""), ("failed", "x"), ("found", "version: 1\n"), None):
        verdict, why = f.gate(False, result)
        assert verdict == "start", result


def test_c4_a_section_and_no_list_waits_and_says_why():
    verdict, why = families().gate(True, ("absent", ""))
    assert verdict == "wait"
    assert "declares a family" in why and "not found" in why


def test_c4_a_failed_read_waits_and_is_asked_again():
    f = families()
    verdict, why = f.gate(True, ("failed", "HTTP 502"))
    assert verdict == "again" and "again" in why
    # A list the reader refuses is a failed read too, and the reason names
    # nothing of the list.
    two = "version: 1\nfamilies:\n  a:\n    repos: [secret-one]\n  b:\n    repos: [secret-one]\n"
    verdict, why = f.gate(True, ("found", two))
    assert verdict == "again" and "secret" not in why


def test_c4_a_section_and_a_list_starts():
    verdict, _ = families().gate(True, ("found", "version: 1\nfamilies:\n  a:\n    repos: [x]\n"))
    assert verdict == "start"


def test_c4_may_start_waits_on_the_family_gate():
    ap = load("autopilot_c4", "autopilot.py")
    f = families()
    policy = {"autopilot": True, "lanes": {ap.LANE: {"enabled": True}}}
    assert ap.may_start(policy, GOOD, "on")[0] is True
    assert ap.may_start(policy, GOOD, "on", family=f.gate(False, None))[0] is True
    wait = f.gate(True, ("absent", ""))
    ok, why = ap.may_start(policy, GOOD, "on", family=wait)
    assert ok is False and why == wait[1]
    assert ap.family_waits(wait) and ap.family_waits(f.gate(True, ("failed", "x")))
    assert not ap.family_waits(f.gate(False, None)) and not ap.family_waits(None)
    # A shape refusal still comes first: the family gate is a wait, never a refusal.
    ok, why = ap.may_start(policy, "### Problem\n\nx\n", "on", family=wait)
    assert why.startswith("the issue is not ready")


def test_c4_the_start_reads_the_section_and_waits_on_the_board():
    wf = (ROOT / ".github" / "workflows" / "autopilot.yml").read_text(encoding="utf-8")
    # The narrowed token: the list's repository alone, read only, minted only
    # when the section is there, on a start.
    m = re.search(r"- name: App token \(the family list, read only\)\n(.*?)\n      - name:", wf, re.S)
    assert m, "the family list's token step"
    step = m.group(1)
    assert "repositories: .families" in step and "permission-contents: read" in step
    assert "steps.famsec.outputs.section == 'yes'" in step
    assert "permission-issues" not in step and "write" not in step
    assert "families.py section" in wf and "families.py gate" in wf
    may = re.search(r"- name: May it start\n(.*?)\n      - name:", wf, re.S).group(1)
    assert "FAMILIES_TOKEN" not in may, "the gate's result goes to may-start, never the token"
    assert "FAMILY_GATE" in may
    # A wait (exit 3) is said on the board through no_round, with no comment
    # and no shape refusal.
    assert re.search(r'if \[ "\$rc" -eq 3 \]; then\s+no_round', may)


def test_c4_may_start_reads_the_gate_from_the_environment():
    ap = load("autopilot_c4_cli", "autopilot.py")
    assert hasattr(ap, "family_of_env"), "autopilot.family_of_env"
    gate = json.dumps({"verdict": "wait", "why": "this repository declares a family and the organisation's family list is not found"})
    assert ap.family_of_env({"FAMILY_GATE": gate}) == ("wait", "this repository declares a family and the organisation's family list is not found")
    assert ap.family_of_env({}) is None
    # A gate that cannot be read is a wait asked again, never a start.
    assert ap.family_of_env({"FAMILY_GATE": "not json"}) == ("again", ap.FAMILY_UNREAD)
