"""#1540: the sweep starts every waiter whose part of the core is free, up to
org.yml `core-starts` per repository. C1: two whose Specs name different
functions both start. C2: two that share one, the older starts and the newer
waits for it. C3: no more than the limit, held starts counted, expedited
first. C4: a waiter that shares nothing with a held start is never told it
waits for it. scripts/autopilot.py's pure core_next and `core-entries`,
scripts/org.py's core_starts, and autopilot-sweep.yml's step with gh stood
in."""
import datetime
import importlib.util
import inspect
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from accepted_fx import graphql_case, person_issue, search_arm, seal, write_issues

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime.datetime(2026, 12, 23, 12, 0, tzinfo=datetime.timezone.utc)
HELD_AT = "2026-12-23T11:30:00Z"
CORE = ["scripts/autopilot.py", "scripts/org.py", ".github/workflows/autopilot-sweep.yml"]
FILE = "scripts/autopilot.py"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def waiter(number, *functions, **more):
    return {"repo": "o/r", "number": number, "entries": [f"{FILE}::{f}" for f in functions], **more}


def held(number, *functions):
    return waiter(number, *functions, at=HELD_AT)


def queue(waiters, started, limit):
    ap = load("autopilot_core_parts", "autopilot.py")
    assert {"core_of", "limit"} <= set(inspect.signature(ap.core_next).parameters), "core_next weighs no parts of the core"
    return ap.core_next(waiters, list(started), NOW, core_of=lambda repo: CORE, limit=limit)


def core_next(waiters, started=(), limit=3):
    got = queue(waiters, started, limit)
    return {n: what for _, n, what in got}


def test_c1_two_waiters_that_share_no_part_both_start():
    assert core_next([waiter(9, "b"), waiter(7, "a")]) == {7: "start", 9: "start"}


def test_c2_of_two_that_share_a_part_the_older_starts_and_the_newer_waits_for_it():
    assert core_next([waiter(9, "a", "b"), waiter(7, "a")]) == {7: "start", 9: "first 7"}
    # A whole file shares with every function of it.
    whole = {"repo": "o/r", "number": 9, "entries": [FILE]}
    assert core_next([whole, waiter(7, "a")]) == {7: "start", 9: "first 7"}


def test_c2_entries_that_are_missing_or_empty_count_as_the_whole_core():
    for unread in ({"repo": "o/r", "number": 9}, {"repo": "o/r", "number": 9, "entries": []}, {"repo": "o/r", "number": 9, "entries": None}):
        assert core_next([unread, waiter(7, "a")]) == {7: "start", 9: "first 7"}
        assert core_next([waiter(10, "a")], [dict(unread, at=HELD_AT)]) == {10: "first 9"}


def test_c2_a_waiter_that_only_shares_with_one_that_did_not_start_starts():
    got = core_next([waiter(7, "a"), waiter(8, "a", "b"), waiter(9, "b")])
    assert got == {7: "start", 8: "first 7", 9: "start"}


def test_c3_no_more_than_the_limit_start_with_the_held_ones_counted():
    waiters = [waiter(n, f"f{n}") for n in (5, 6, 7, 8)]
    assert core_next(waiters) == {5: "start", 6: "start", 7: "start", 8: "full 3"}
    assert core_next(waiters, [held(1, "x"), held(2, "y")]) == {5: "start", 6: "full 3", 7: "full 3", 8: "full 3"}
    # A start let go counts no more.
    gone = dict(held(1, "x"), at="2026-12-23T06:00:00Z")
    assert core_next(waiters, [gone]) == {1: "expired", 5: "start", 6: "start", 7: "start", 8: "full 3"}


def test_c3_the_expedited_ones_go_first():
    waiters = [waiter(5, "a"), waiter(6, "b"), waiter(9, "c", expedite=True)]
    assert core_next(waiters, limit=2) == {9: "start", 5: "start", 6: "full 2"}


def test_c3_the_limit_is_each_repository_s():
    got = queue([waiter(7, "a"), dict(waiter(3, "b"), repo="o/s")], [], 1)
    assert got == [("o/r", 7, "start"), ("o/s", 3, "start")]


def test_c4_a_held_start_is_named_only_to_a_waiter_that_shares_its_part():
    got = core_next([waiter(7, "b"), waiter(9, "a")], [held(5, "a")])
    assert got == {7: "start", 9: "first 5"}
    # With the repository full it still is not told it waits for that start.
    assert core_next([waiter(7, "b")], [held(5, "a")], limit=1) == {7: "full 1"}


def test_the_setting_is_a_whole_number_of_1_or_more():
    org = load("org_core_starts", "org.py")
    assert hasattr(org, "core_starts"), "org.yml has no limit of starts on the core"
    assert (org.core_starts({}), org.core_starts({"core-starts": 3})) == (1, 3)
    for bad in (0, -1, "3", 2.5, True, None, [3]):
        with pytest.raises(ValueError):
            org.core_starts({"core-starts": bad})
    assert org.core_starts(org.load()) == 3


def body(*entries):
    return "### Spec: files\n\n" + "\n".join(entries) + "\n\n### Spec: tests\n\n- C1 → tests/test_x.py\n"


def entries_of(tmp_path, text, files=""):
    path = tmp_path / "body.md"
    path.write_text(text, encoding="utf-8")
    done = subprocess.run(["python3", str(ROOT / "scripts/autopilot.py"), "core-entries"], capture_output=True, text=True, timeout=60,
                          env=dict(os.environ, GITHUB_REPOSITORY="o/r", BODY=str(path), FILES=files))
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == 1, done.stdout
    return json.loads(done.stdout)


def test_core_entries_gives_the_spec_s_parts_of_the_core_and_the_board_s(tmp_path):
    text = body(f"- `{FILE}::core_next`", "docs/workflows.md")
    assert entries_of(tmp_path, text) == [f"{FILE}::core_next"]
    assert entries_of(tmp_path, text, f"scripts/org.py::core\n{FILE}::core_next\nREADME.md") == [f"{FILE}::core_next", "scripts/org.py::core"]
    assert entries_of(tmp_path, "body") == []


class World:
    """o/r with accepted issues #7 and #9 waiting on the core and #5, whose
    start may be held; each issue's Spec is its own. No open pull request."""

    def __init__(self, tmp_path, specs):
        self.tmp = tmp_path
        self.fx = tmp_path / "fx"
        self.fx.mkdir()
        (tmp_path / ".dx-central").symlink_to(ROOT)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        self.log = tmp_path / "calls.log"
        self.log.write_text("")
        for n in (5, 7, 9):
            seal(self.fx, n)
            (tmp_path / f"spec-{n}.md").write_text(specs.get(n, "body"), encoding="utf-8")
        (bin_dir / "gh").write_text(
            "#!/bin/bash\n"
            f'echo "gh $*" >> "{self.log}"\n'
            'case "$*" in\n'
            "  'search prs'*) ;;\n"
            + graphql_case(write_issues(tmp_path, {n: person_issue(n) for n in (5, 7, 9)}))
            + search_arm([9, 7, 5], when="'label:\"accepted\"'") + search_arm() +
            f"  'issue view '*'--json body'*) cat \"{tmp_path}/spec-$3.md\" ;;\n"
            "esac\n")
        (bin_dir / "gh").chmod(0o755)
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path), GITHUB_REPOSITORY="o/r",
                        RECEIPTS_FIXTURE=str(self.fx), OWNER="o", REPO="o/r", DX_BOT_APP="dilux-bot", DX_BOT_LOGIN="dilux-bot[bot]")
        self.env.pop("DX_IO", None)

    def state(self, number, value):
        done = subprocess.run(["python3", str(ROOT / "scripts/receipts.py"), "state", "set", value], env=dict(self.env, NUMBER=str(number)),
                              capture_output=True, text=True, timeout=60, cwd=self.tmp)
        assert done.returncode == 0, done.stdout + done.stderr

    def settings(self, old, new):
        """The engine's checkout with org.yml's line OLD as NEW."""
        engine = self.tmp / ".dx-central"
        engine.unlink()
        engine.mkdir()
        for path in ROOT.iterdir():
            if path.name not in ("org.yml", "scripts", ".git"):
                (engine / path.name).symlink_to(path)
        shutil.copytree(ROOT / "scripts", engine / "scripts", ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
        text = (ROOT / "org.yml").read_text(encoding="utf-8")
        assert text.count(old) == 1, old
        (engine / "org.yml").write_text(text.replace(old, new), encoding="utf-8")

    def sweep(self, code=0):
        steps = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))["jobs"]["sweep"]["steps"]
        run = next(s for s in steps if s.get("name") == "Bring each one in step")["run"]
        done = subprocess.run(["bash", "-c", run], env=self.env, capture_output=True, text=True, timeout=120, cwd=self.tmp)
        assert done.returncode == code, done.stdout + done.stderr
        return done.stdout

    def started(self):
        return sorted(re.findall(r"gh issue edit (\d+) --repo o/r --add-label autopilot:continue", self.log.read_text()))


def test_c1_the_sweep_starts_two_whose_specs_name_different_functions(tmp_path):
    w = World(tmp_path, {7: body(f"{FILE}::core_next"), 9: body(f"{FILE}::core_comment")})
    for n in (7, 9):
        w.state(n, "core_wait=4")
    out = w.sweep()
    assert w.started() == ["7", "9"], out


def test_c2_the_sweep_starts_the_older_of_two_that_name_the_same_function(tmp_path):
    w = World(tmp_path, {7: body(f"{FILE}::core_next"), 9: body(f"{FILE}::core_next")})
    for n in (7, 9):
        w.state(n, "core_wait=4")
    out = w.sweep()
    assert w.started() == ["7"], out
    assert "o/r#9: still waits, #7 goes first" in out


def test_c4_the_sweep_starts_a_waiter_beside_a_held_start_it_shares_nothing_with(tmp_path):
    w = World(tmp_path, {5: body(f"{FILE}::core_busy"), 7: body(f"{FILE}::core_next"), 9: body(f"{FILE}::core_busy")})
    at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    w.state(5, f'core_started="{at}"')
    for n in (7, 9):
        w.state(n, "core_wait=4")
    out = w.sweep()
    assert w.started() == ["7"], out
    assert "o/r#7: still waits" not in out
    assert "o/r#9: still waits, #5 goes first" in out


def test_a_spec_that_names_no_part_of_the_core_starts_alone_in_the_sweep(tmp_path):
    w = World(tmp_path, {7: "body", 9: body(f"{FILE}::core_next")})
    for n in (7, 9):
        w.state(n, "core_wait=4")
    out = w.sweep()
    assert w.started() == ["7"], out
    assert "o/r#9: still waits, #7 goes first" in out


def test_a_setting_that_cannot_be_read_starts_nothing_and_fails_the_step_at_its_end(tmp_path):
    w = World(tmp_path, {7: body(f"{FILE}::core_next")})
    w.state(7, "core_wait=4")
    w.settings("core-starts: 3\n", "core-starts: 0\n")
    out = w.sweep(code=1)
    assert w.started() == [], out
    # Said with the step's closing lines, after whatever else it could do.
    assert out.splitlines()[-1] == "::error::which issues start on the core could not be decided: none starts."


def test_c3_the_sweep_says_when_the_repository_is_at_its_limit(tmp_path):
    w = World(tmp_path, {7: body(f"{FILE}::core_next"), 9: body(f"{FILE}::core_comment")})
    for n in (7, 9):
        w.state(n, "core_wait=4")
    w.settings("core-starts: 3\n", "core-starts: 1\n")
    out = w.sweep()
    assert w.started() == ["7"], out
    assert "o/r#9: still waits: 1 starts on the core already run in o/r" in out
