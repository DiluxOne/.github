"""#1717: a run dilux-bot starts reaches the model. claude-code-action ends
before it asks the model when the run's actor is a bot `allowed_bots` does not
name, and the sweep starts the split as dilux-bot."""
import pathlib

import yaml

WORKFLOW = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/autopilot.yml"
ACTION = "anthropics/claude-code-action@"
APP = "${{ vars.DX_BOT_APP }}"
TRIES = [f"The model proposes the parts (try {n})" for n in (1, 2, 3)]


def model_steps(text):
    """{step name: its `with`} of every step of the action in a workflow."""
    jobs = yaml.safe_load(text)["jobs"]
    return {step.get("name", step["uses"]): step.get("with") or {}
            for job in jobs.values() for step in job.get("steps") or []
            if str(step.get("uses", "")).startswith(ACTION)}


def unnamed(steps):
    """The steps whose `allowed_bots` is not the bot's App alone."""
    return [name for name, given in steps.items() if given.get("allowed_bots") != APP]


def test_c1_c2_each_try_of_the_split_lets_the_bot_in_and_only_it():
    steps = model_steps(WORKFLOW.read_text(encoding="utf-8"))
    assert {name: steps[name].get("allowed_bots") for name in TRIES} == dict.fromkeys(TRIES, APP)


def test_c3_every_model_step_of_the_autopilot_names_the_bot():
    steps = model_steps(WORKFLOW.read_text(encoding="utf-8"))
    assert len(steps) >= 5
    assert unnamed(steps) == [], "claude-code-action refuses a run dilux-bot starts in these steps"


def test_c3_a_step_without_it_or_open_to_any_bot_is_named():
    steps = {"none": {}, "any": {"allowed_bots": "*"}, "the bot": {"allowed_bots": APP}}
    assert unnamed(steps) == ["none", "any"]
