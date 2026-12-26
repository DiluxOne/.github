"""#1421, the review of #1434: every step that runs claude-code-action on
a pull request the bot may have opened (the reviews of claude-review.yml
and the second review inside merge-verdict.yml, whose run the bot starts)
names the bots it allows: `dependabot[bot]` and the App's own slug, read
from the job's App token step. Without it the action refuses a bot as its
actor, the review gives no answer, and no engine change ever merges."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
REVIEWS = ["claude-review.yml", "merge-verdict.yml"]


def action_steps():
    for name in REVIEWS:
        wf = yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))
        for key, job in (wf.get("jobs") or {}).items():
            steps = job.get("steps") or []
            for step in steps:
                if "anthropics/claude-code-action" in str(step.get("uses", "")):
                    yield name, key, steps, step


def test_every_review_step_names_the_bots_it_allows():
    found = list(action_steps())
    assert any(n == "merge-verdict.yml" for n, _, _, _ in found), found
    wrong = []
    for name, key, steps, step in found:
        allowed = str((step.get("with") or {}).get("allowed_bots", ""))
        bots = [b.strip() for b in allowed.split(",")]
        if "dependabot[bot]" not in bots or "${{ steps.bot.outputs.app-slug }}" not in bots:
            wrong.append(f"{name}: {key}: {step.get('name')}: allowed_bots {allowed!r}")
    assert not wrong, "\n".join(wrong)


def test_the_slug_comes_from_the_jobs_app_token_step():
    for name, key, steps, step in action_steps():
        before = steps[:steps.index(step)]
        bot = [s for s in before if s.get("id") == "bot"]
        assert bot and "actions/create-github-app-token" in str(bot[0].get("uses", "")), f"{name}: {key}: no App token step `bot` before {step.get('name')}"
        assert step.get("if") is None or bot[0].get("if") in (None, step.get("if")), f"{name}: {key}: the App token step runs less often than {step.get('name')}"
