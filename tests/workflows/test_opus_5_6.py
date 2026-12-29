"""#1648: the engine works with Claude Opus 5.6 wherever it used Opus 5.5.
Every setting that selected `claude-opus-5-5` selects `claude-opus-5-6`
(C1), what the engine signs names Claude Opus 5.6 (C2), a line it signed as
Opus 5.5 before is still read as its own (C3), and the steps that use Sonnet
keep their model (C4)."""
import importlib.util
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
OLD, NEW, SONNET = "claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-5"
MODEL_FLAG = re.compile(r"--model\s+(\S+)")
# A `model:` input of a step (the token probe's), or a policy's.
MODEL_KEY = re.compile(r"^\s*model:\s*([\w.-]+)\s*$", re.M)


def models(path):
    text = path.read_text(encoding="utf-8")
    return MODEL_FLAG.findall(text) + MODEL_KEY.findall(text)


def flags(name):
    return MODEL_FLAG.findall((WORKFLOWS / name).read_text(encoding="utf-8"))


def policy():
    return yaml.safe_load((ROOT / "policy/review-policy.default.yml").read_text(encoding="utf-8"))


def test_c1_no_setting_selects_opus_5_5():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        assert OLD not in models(path), path.name
    assert OLD not in (ROOT / ".github/actions/claude-token/action.yml").read_text(encoding="utf-8")
    # The ten `--model` that selected Opus 5.5 select Opus 5.6.
    for name, n in (("autopilot.yml", 5), ("issue-repro.yml", 1), ("issue-triage.yml", 1),
                    ("nightly-review.yml", 2), ("security-fix.yml", 1)):
        assert flags(name).count(NEW) == n, name
    assert policy()["second-review"]["model"] == NEW
    assert OLD not in (ROOT / "policy/review-policy.default.yml").read_text(encoding="utf-8")


SIGNED = "Claude Opus 5.6 (Anthropic)"
# Recorded history, kept as it was written (out of scope): the changelog, the
# old issues kept as eval cases and the fixtures that record old bodies.
HISTORY = ("CHANGELOG.md", "evals/", "tests/workflows/fixtures/supersede/pr135.md", "scripts/fixtures/waiting.json",
           "tests/workflows/test_opus_5_6.py")
# Self-test inputs, any version reads the same (out of scope, like
# security-patch.py's): the engine signs nothing with them. They are left as
# they were so the change touches no protected script the issue does not ask
# for (G7, #1421). conventions.sh's own hint, which the Spec names, is checked
# on its own below.
INPUTS = ("scripts/credits.py", "scripts/issue-schema.py", "scripts/api-commit.py", "scripts/conventions.sh")
HINT = "e.g. \\\"🤖 AI-assisted · Claude Opus 5.6 (Anthropic)\\\""
# The one line that names the old signature on purpose: how the engine still
# reads a line it signed before (C3).
KEPT = 'AI_LINE_5_5 = "🤖 AI-generated · Claude Opus 5.5 (Anthropic)"'
CONSTANT = re.compile(r'^(?:AI|AI_LINE|BUG_AI|ASSISTED) = "(.*)"$', re.M)


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_opus_5_6", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c2_what_the_engine_signs_names_opus_5_6():
    ap = autopilot()
    assert ap.AI_LINE == f"🤖 AI-generated · {SIGNED}"
    assert ap.ASSISTED == f"Assisted-by: {SIGNED}"
    found = 0
    for path in sorted((ROOT / "scripts").glob("*.py")):
        for value in CONSTANT.findall(path.read_text(encoding="utf-8")):
            if "Claude Opus" in value:
                assert SIGNED in value, (path.name, value)
                found += 1
    assert found >= 14
    # Every AI and Assisted-by line the workflows and scripts write with Opus
    # (a Sonnet step signs with its own name).
    line = re.compile(r"(?:🤖 AI-(?:generated|assisted) · |Assisted-by: )(Claude Opus [^\"'\\\n]*?\(Anthropic\))")
    for path in sorted(list(WORKFLOWS.glob("*.yml")) + list((ROOT / "scripts").glob("*.*"))):
        if path.relative_to(ROOT).as_posix() in INPUTS:
            continue
        for name in line.findall(path.read_text(encoding="utf-8")):
            assert name == SIGNED or name == "Claude Opus 5.5 (Anthropic)" and path.name == "autopilot.py", (path.name, name)


def test_c2_no_opus_5_5_left_outside_recorded_history():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    left = []
    for rel in filter(None, files):
        if rel.startswith(HISTORY + INPUTS) or not (ROOT / rel).is_file():
            continue
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        left += [f"{rel}: {ln.strip()}" for ln in text.splitlines() if "Claude Opus 5.5" in ln and ln.strip() != KEPT]
    assert left == []


def test_c2_the_conventions_hint_names_opus_5_6():
    # The Spec (C2) names conventions.sh's hint: the line it tells a person to use.
    text = (ROOT / "scripts/conventions.sh").read_text(encoding="utf-8")
    hint = [ln for ln in text.splitlines() if "Replace the" in ln and "Generated with" in ln]
    assert len(hint) == 1 and HINT in hint[0], hint


OLD_LINE = "🤖 AI-generated · Claude Opus 5.5 (Anthropic)"
NEW_LINE = f"🤖 AI-generated · {SIGNED}"


def test_c3_a_retry_comment_signed_as_either_is_read_without_its_line():
    ap = autopilot()
    for signed in (OLD_LINE, NEW_LINE):
        body = f"{ap.RETRY}\nIt ran out of turns.\n\n{signed}"
        note = ap.retry_note([{"author": {"login": ap.BOT_LOGINS[0]}, "createdAt": "2026-12-19T01:00:00Z", "body": body}])
        assert note == "It ran out of turns.\n", signed
        # Someone else's look-alike is still never read, whatever line it carries.
        assert ap.retry_note([{"author": {"login": "mallory"}, "createdAt": "2026-12-19T01:00:00Z", "body": body}]) == ""


def test_c3_set_tested_keeps_either_line_at_the_end_of_a_body():
    ap = autopilot()
    for signed in (OLD_LINE, NEW_LINE):
        body = f"## 📝 What changes\n\nx\n\n## 🧪 How I tested it\n\n{ap.TESTED}\n_later_\n\n{signed}\n"
        out = ap.set_tested(body, "Ran the tests.")
        assert out.rstrip().endswith(signed), signed
        assert "Ran the tests." in out and "_later_" not in out
        assert out.count("🤖 AI-generated") == 1


SONNET_STEPS = {"issue-accepted.yml": 3, "review-reply.yml": 1, "org-drift.yml": 1}


def test_c4_the_sonnet_steps_keep_their_model():
    for name, n in SONNET_STEPS.items():
        assert flags(name).count(SONNET) == n, name
    review = (WORKFLOWS / "claude-review.yml").read_text(encoding="utf-8")
    assert re.findall(r"\bmodel=(claude-[\w.-]+)", review) == [SONNET]
    autonomy = yaml.safe_load((ROOT / "policy/autonomy.yml").read_text(encoding="utf-8"))
    assert autonomy["security-patch"]["reviewer-model"] == SONNET
    assert [policy()["review"][k]["model"] for k in ("low", "medium", "high")] == [SONNET] * 3
    # Every other model the workflows select is Opus 5.6.
    for path in sorted(WORKFLOWS.glob("*.yml")):
        others = [m for m in models(path) if m.startswith("claude-") and m != SONNET]
        assert set(others) <= {NEW}, (path.name, others)
