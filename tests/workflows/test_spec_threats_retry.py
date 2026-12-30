"""A Spec G3 refuses only for its missing threats section gets one second
chance in the same run (#1007): the `spec` helper checks G3 on the PRD and
the agent's Spec, with the threat trigger on the Spec (#958), and asks for
the section once, naming what fired; a second refusal queues a stop a
person can act on."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

PRD = ("### Problem\n\nThe login form loses its value.\n\n### Scope\n\n- The form keeps it.\n\n### Out of scope\n\n- None.\n\n"
       "### Acceptance criteria\n\nC1: Given a form, when it is sent, then it keeps its value.\n\n### Criticality\n\nNormal\n")
SPEC = ("### Spec: approach\n\nKeep the value the browser's password bubble shows.\n\n### Spec: files\n\n- src/form.js\n\n"
        "### Spec: tests\n\n- C1 → tests/form.test.js\n\n"
        "### Spec: facts\n\n- FACT-01 quote supports: C1\n  file: src/form.js\n  line: 1\n  text: `const value = field.value;`\n\nrevert: no\n")
THREATS = "\n### Spec: threats\n\n- Spoofing: the field is the user's own; nothing is stored.\n"


@pytest.fixture(autouse=True)
def checkout(tmp_path_factory, monkeypatch):
    """The repository the Spec is about, where the helper runs (#1880: a
    Bug's Spec states a fact of it, which G3 checks at its HEAD)."""
    root = tmp_path_factory.mktemp("checkout")
    (root / "src").mkdir()
    (root / "src" / "form.js").write_text("const value = field.value;\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "chore: base"]):
        subprocess.run(["git", *args], cwd=root, env=env, check=True, capture_output=True)
    monkeypatch.chdir(root)


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot", ROOT / "scripts/autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    return ap


def io_dir(tmp_path, issue_type="Bug"):
    d = tmp_path / ".dx-io"
    d.mkdir(parents=True)
    (d / "g3.json").write_text(json.dumps({"type": issue_type, "kind": "", "prd": PRD}), encoding="utf-8")
    return d


def run_spec(ap, d, text):
    f = d / "spec.md"
    f.write_text(text, encoding="utf-8")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = ap.agent_helper(["spec", str(f)], str(d))
    return rc, out.getvalue()


def outbox(d):
    f = d / "outbox.jsonl"
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()] if f.exists() else []


def test_c1_threats_alone_asks_once_then_queues_the_spec_that_passes(tmp_path):
    ap = autopilot()
    d = io_dir(tmp_path)
    rc, said = run_spec(ap, d, SPEC)
    assert rc != 0
    assert outbox(d) == []
    assert "### Spec: threats" in said and "authentication" in said and '"password"' in said
    rc, said = run_spec(ap, d, SPEC + THREATS)
    assert rc == 0
    got = outbox(d)
    assert [i["kind"] for i in got] == ["spec"]
    assert got[0]["text"] == SPEC + THREATS


def test_c1_threats_only_reads_the_errors():
    ap = autopilot()
    assert hasattr(ap, "threats_only")
    assert ap.threats_only(["### Spec: threats is missing or empty: the change touches x"]) is True
    assert ap.threats_only([]) is False
    assert ap.threats_only(["### Spec: threats is missing or empty", "### Spec: tests: no test named for C2"]) is False


def test_c1_prep_leaves_the_prd_alone_for_the_helper(tmp_path, monkeypatch):
    ap = autopilot()
    body = tmp_path / "body.md"
    body.write_text("### What happened\n\nA report the agent never reads.\n\n" + PRD, encoding="utf-8")
    monkeypatch.setenv("BODY", str(body))
    monkeypatch.setenv("ISSUE_TYPE", "Bug")
    monkeypatch.setenv("KIND", "wordpress-plugin")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert ap.main(["g3-input"]) == 0
    got = json.loads(out.getvalue())
    assert (got["type"], got["kind"]) == ("Bug", "wordpress-plugin")
    assert "### Problem" in got["prd"] and "A report" not in got["prd"]
    wf = (ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")
    assert 'autopilot.py g3-input > "$DX_IO/g3.json"' in wf


def test_c1_no_g3_input_queues_as_before(tmp_path):
    ap = autopilot()
    d = tmp_path / ".dx-io"
    d.mkdir()
    rc, _ = run_spec(ap, d, SPEC)
    assert rc == 0
    assert [i["kind"] for i in outbox(d)] == ["spec"]


def test_c2_a_second_spec_still_without_threats_stops(tmp_path):
    ap = autopilot()
    d = io_dir(tmp_path)
    run_spec(ap, d, SPEC)
    rc, said = run_spec(ap, d, SPEC)
    got = outbox(d)
    assert [i["kind"] for i in got] == ["stop"]
    text = got[0]["text"]
    assert "authentication" in text and "a password or a session" in text and '"password"' in text
    assert "### Spec: threats" in text
    assert "End now" in said
    comment = ap.stop_comment(text)
    assert "needs-human" in comment and '"password"' in comment


def test_c2_threats_left_after_a_first_refusal_queues_the_same_stop(tmp_path):
    ap = autopilot()
    d = io_dir(tmp_path)
    run_spec(ap, d, SPEC)
    assert outbox(d) == []
    assert hasattr(ap, "threats_left")
    assert ap.threats_left(str(d)) is True
    got = outbox(d)
    assert [i["kind"] for i in got] == ["stop"]
    assert "authentication" in got[0]["text"] and '"password"' in got[0]["text"]
    # Once is enough, and nothing when the agent queued its Spec or stopped.
    assert ap.threats_left(str(d)) is False
    assert len(outbox(d)) == 1


def test_c2_threats_left_does_nothing_without_a_refusal_or_with_a_spec(tmp_path):
    ap = autopilot()
    assert hasattr(ap, "threats_left")
    d = io_dir(tmp_path)
    assert ap.threats_left(str(d)) is False
    assert outbox(d) == []
    run_spec(ap, d, SPEC)
    run_spec(ap, d, SPEC + THREATS)
    assert ap.threats_left(str(d)) is False
    assert [i["kind"] for i in outbox(d)] == ["spec"]


def test_c2_the_spec_job_runs_threats_left_before_it_keeps_the_outbox():
    wf = (ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")
    import yaml
    steps = yaml.safe_load(wf)["jobs"]["spec"]["steps"]
    run = next(s for s in steps if s.get("name") == "What the agent left")["run"]
    assert "autopilot.py threats-left" in run
    assert run.index("threats-left") < run.index("cp .dx-io/outbox.jsonl")


NO_TEST_SPEC = SPEC.replace("- C1 → tests/form.test.js\n", "- tests/form.test.js\n")


def test_c3_a_spec_refused_for_anything_else_is_queued_as_today(tmp_path):
    ap = autopilot()
    assert hasattr(ap, "spec_g3")
    for i, text in enumerate((NO_TEST_SPEC + THREATS, NO_TEST_SPEC)):
        d = io_dir(tmp_path / str(i))
        errors, _ = ap.spec_g3(str(d), text)
        # G3 in the helper sees the refusal, and leaves it to the draft job's.
        assert any("no test named for C1" in e for e in errors)
        assert ap.threats_only(errors) is False
        rc, said = run_spec(ap, d, text)
        assert rc == 0 and "Kept" in said
        assert [x["kind"] for x in outbox(d)] == ["spec"]
        assert not (d / "threats-refused.txt").exists()
        assert ap.threats_left(str(d)) is False


def test_c3_a_spec_with_no_threat_and_its_tests_passes_untouched(tmp_path):
    ap = autopilot()
    calm = SPEC.replace("Keep the value the browser's password bubble shows.", "Keep the value the field shows.")
    d = io_dir(tmp_path)
    assert hasattr(ap, "spec_g3")
    assert ap.spec_g3(str(d), calm) == ([], [])
    rc, _ = run_spec(ap, d, calm)
    assert rc == 0 and [x["kind"] for x in outbox(d)] == ["spec"]


ASKED = "because a maintainer asked for it"


def test_c4_an_answer_asking_for_threats_makes_the_phase_required():
    ap = autopilot()
    answer = "Add a ### Spec: threats section to the Spec, a short STRIDE, and go on."
    p = ap.prompt_spec("o/r", 7, PRD, issue_type="Bug", answer=answer)
    assert answer in p
    assert "### Spec: threats" in p and ASKED in p
    assert "otherwise leave it out" not in p


def test_c4_without_such_an_answer_the_phase_stays_conditional():
    ap = autopilot()
    for answer in ("", "Keep the field's value; the form is enough."):
        p = ap.prompt_spec("o/r", 7, PRD, issue_type="Bug", answer=answer)
        assert ASKED not in p
        assert "otherwise leave it out" in p
    assert hasattr(ap, "asks_threats")
    assert ap.asks_threats("Write the threats section") is True
    assert ap.asks_threats("A STRIDE, please") is True
    assert ap.asks_threats("Keep going") is False
    # A Feature's Spec has the phase already, as before.
    assert ASKED not in ap.prompt_spec("o/r", 7, PRD, issue_type="Feature", answer="Write the threats section")
