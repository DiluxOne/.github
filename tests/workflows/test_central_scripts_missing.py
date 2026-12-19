"""C4 (#1329): a shared job whose central scripts are missing says so.

On 2026-12-18 the claim check's fetch of DiluxOne/.github could not reach
github.com and the job failed later on `python3: can't open file ...
claim.py`. Now the step that fetches `.dx-central` fails itself, with one
sentence, when its scripts are not there: after every try failed, or after
a fetch that left no `.dx-central/scripts`."""
import pytest

from steps import run, step

MESSAGE = "The central scripts could not be fetched"
DOWN = """case " $* " in
  *" fetch "*|*" clone "*) echo "fatal: unable to access 'https://github.com/DiluxOne/.github/': Failed to connect to github.com port 443" >&2; exit 128;;
esac
exit 0"""
EMPTY = "exit 0"

STEPS = [("autopilot.yml", "work"), ("autopilot.yml", "prep"), ("issue-claim.yml", "claim"), ("issue-claim.yml", "more"),
         ("issue-claim.yml", "daily")]


@pytest.mark.parametrize("git", [DOWN, EMPTY], ids=["unreachable", "empty"])
@pytest.mark.parametrize("wf,job", STEPS)
def test_missing_central_scripts_fail_with_one_sentence(tmp_path, wf, job, git):
    ran = run(step(wf, "The organisation's scripts and policy", job), tmp_path, env={"REF": "main"},
              stubs={"git": git, "sleep": "exit 0"}, central=False)
    assert ran.code != 0
    assert MESSAGE in ran.stdout + ran.stderr
    assert "can't open file" not in ran.stdout + ran.stderr
    if git == DOWN:
        assert len([c for c in ran.of("git") if "fetch" in c]) == 5
