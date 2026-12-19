"""C1 (#1329): a fetch from github.com that fails once is tried again.

On 2026-12-18 GitHub's network dropped for two minutes and the work job's
checkout could not reach github.com: nothing was tried again, the round
never started and a person had to pick it up. Every raw `git clone` or
`git fetch` of github.com in a workflow's `run:` goes through the same
inline retry, `dx_retry`, of 5 tries with waits of 10, 20, 40 and 80 s."""
import re

import pytest

from steps import ROOT, run, step, steps_of

# The stub git: the first fetch or clone cannot reach github.com, the next
# one (and every other git command) succeeds.
FLAKY = """case " $* " in
  *" fetch "*|*" clone "*)
    n=$(cat "$DX_CALLS.net" 2>/dev/null || echo 0); echo $((n + 1)) > "$DX_CALLS.net"
    if [ "$n" = 0 ]; then echo "fatal: unable to access 'https://github.com/o/r/': Failed to connect to github.com port 443" >&2; exit 128; fi;;
esac
exit 0"""

ENV = {"TOKEN": "t", "DEFAULT": "main", "BRANCH": "", "REPRO_TEST": "", "REF": "main",
       "DX_BOT_LOGIN": "bot[bot]", "DX_BOT_ID": "1", "GITHUB_SERVER_URL": "https://github.com"}

STEPS = [("autopilot.yml", "work", "The working tree"),
         ("autopilot.yml", "work", "The organisation's scripts and policy"),
         ("issue-claim.yml", "claim", "The organisation's scripts and policy")]


def network(ran):
    return [c for c in ran.of("git") if "fetch" in c or "clone" in c]


@pytest.mark.parametrize("wf,job,name", STEPS)
def test_a_fetch_that_fails_once_is_tried_again(tmp_path, wf, job, name):
    ran = run(step(wf, name, job), tmp_path, env=ENV, stubs={"git": FLAKY, "sleep": "exit 0"},
              central=False, files={".dx-central/scripts/autopilot.py": ""})
    assert ran.code == 0, ran.stderr
    assert len(network(ran)) == 2, ran.calls
    assert ran.of("sleep") == [["10"]]


RETRY = re.compile(r"^\s*dx_retry\(\) \{ .*\}$", re.M)
# A git clone or fetch, with its options before the verb.
GIT_NET = re.compile(r"(?:^|[^\w-])((?:dx_retry )?)git (?:-[cC] \S+ )*(?:clone|fetch)\b")


def remote(line):
    """Whether LINE's clone or fetch reaches github.com: a URL of it, or the
    working tree's fetch of origin with the job's token."""
    return "github.com" in line or "$GITHUB_SERVER_URL" in line or ("http.extraheader" in line and " origin" in line)


def unwrapped():
    out, defs = [], set()
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for job, s in steps_of(wf.name):
            text = s.get("run") or ""
            for line in text.splitlines():
                m = GIT_NET.search(line)
                if m and remote(line) and not m.group(1):
                    out.append(f"{wf.name} {job} {s.get('name') or s.get('id')}: {line.strip()}")
            if "dx_retry git" in text:
                found = RETRY.findall(text)
                if len(found) != 1:
                    out.append(f"{wf.name} {job} {s.get('name') or s.get('id')}: dx_retry is not defined once")
                defs.update(f.strip() for f in found)
    return out, defs


def test_every_fetch_of_github_sits_in_the_retry():
    out, defs = unwrapped()
    assert out == []
    # The same loop everywhere: one definition.
    assert len(defs) == 1, defs
