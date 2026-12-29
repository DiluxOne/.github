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
