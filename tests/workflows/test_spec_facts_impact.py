"""#1882 C5 (P3 of #1361): the Spec's prompt gets the impact map of what the
PRD names, built whole from git with no model (scripts/impact.py), and G3's
check of the Spec as the autopilot hands it over (the `spec` helper) refuses
a Spec that leaves a caller or a test of that map unnamed, until the Spec
names it in `Spec: files` or `Spec: tests`, or says why it does not change
with a `- <path>: unchanged, <why>` line in `Spec: impact`."""
import importlib.util
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_c5", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


impact = load("impact")
schema = load("issue-schema")
ap = load("autopilot")

PRD = """### Problem

The REST route answers too much: `dx_rest_boot()` in `includes/rest.php` registers it.

### Scope

- The route's answer.

### Out of scope

- Other routes.

### Acceptance criteria

- C1: Given the route, when it is called, then it answers less.

### Criticality

Normal
"""


def needs(mod, name, *params):
    """The function NAME of MOD, asserted to exist and to take PARAMS, so the
    code as it was fails here on an assertion, not on a TypeError."""
    fn = getattr(mod, name, None)
    assert callable(fn), f"{name} exists"
    missing = [p for p in params if p not in inspect.signature(fn).parameters]
    assert not missing, f"{name} takes {', '.join(missing)}"
    return fn


def git(cwd, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout


def write(repo, path, text):
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text, encoding="utf-8")


def scratch(tmp_path, callers=1):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, ".github/review-policy.yml", "kind: wordpress-plugin\n")
    write(repo, "includes/rest.php", "<?php\nfunction dx_rest_boot() {\n  register_rest_route( 'dx/v1', '/items', array() );\n}\n")
    write(repo, "plugin.php", "<?php\nrequire_once __DIR__ . '/includes/rest.php';\n")
    write(repo, "lib/boot.php", "<?php\ndx_rest_boot();\n")
    for i in range(callers - 1):
        write(repo, f"lib/more_{i:03d}.php", "<?php\ndx_rest_boot();\n")
    write(repo, "tests/Unit/RestTest.php", "<?php\n// includes/rest.php\nclass RestTest {}\n")
    write(repo, "readme.txt", "A plugin.\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: base")
    return repo


def callers_of(parts):
    return {f for entry in parts["callers"] for f in entry[1]}


# --- impact.py: the map, whole, of what the PRD names ---------------------------

def test_c5_the_whole_map_of_the_prd_finds_its_callers_and_tests(tmp_path):
    repo = scratch(tmp_path)
    needs(impact, "render", "whole")
    parts = needs(impact, "prd_map")(str(repo), PRD, "wordpress-plugin", "r")
    assert parts["files"] == ["includes/rest.php"]
    assert "tests/Unit/RestTest.php" in parts["tests"]
    assert {"plugin.php", "lib/boot.php"} <= callers_of(parts)
    assert "readme.txt" not in callers_of(parts)
    shown = impact.render(parts, whole=True)
    assert "`plugin.php`" in shown and "`lib/boot.php`" in shown and "`tests/Unit/RestTest.php`" in shown


def test_c5_build_takes_paths_and_symbols_and_whole_lifts_the_caps(tmp_path):
    repo = scratch(tmp_path)
    needs(impact, "build", "paths", "symbols", "whole")
    many = [f"sym_{i:03d}_name" for i in range(impact.NAMES + 5)] + ["dx_rest_boot"]
    cut = impact.build(str(repo), kind="", repo="r", paths=["includes/rest.php"], symbols=many)
    whole = impact.build(str(repo), kind="", repo="r", paths=["includes/rest.php"], symbols=many, whole=True)
    assert "lib/boot.php" not in callers_of(cut), "past NAMES, today's map stops searching"
    assert "lib/boot.php" in callers_of(whole), "the whole map searches every name"


def test_c5_render_whole_is_not_cut_at_the_limit(tmp_path):
    needs(impact, "render", "whole")
    parts = {"files": [f"src/f{i:04d}.py" for i in range(400)], "surface": [], "tests": {f"t/test_{i}.py": [] for i in range(40)},
             "callers": [], "kind": "", "declared": True}
    whole = impact.render(parts, whole=True)
    assert len(whole.encode()) > impact.LIMIT and "left out" not in whole
    assert "t/test_39.py" in whole, "nor at MAX_TESTS"
    assert len(impact.render(parts).encode()) <= impact.LIMIT, "today's render keeps its 4 KB"


def test_c5_per_name_keeps_its_first_ten_and_counts_the_rest(tmp_path):
    needs(impact, "build", "paths", "symbols", "whole")
    repo = scratch(tmp_path, callers=impact.PER_NAME + 3)
    parts = impact.build(str(repo), kind="", repo="r", paths=[], symbols=["dx_rest_boot"], whole=True)
    entry = [e for e in parts["callers"] if "dx_rest_boot" in e[0]][0]
    # 13 files call it, and includes/rest.php defines it: 14, 10 shown.
    assert len(entry[1]) == impact.PER_NAME and entry[2] == 4
    assert "and 4 more" in impact.render(parts, whole=True)


def test_c5_the_cli_prints_the_prd_map_whole(tmp_path):
    repo = scratch(tmp_path)
    write(tmp_path, "prd.md", PRD)
    ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "impact.py"), "map", "--whole", "--prd", str(tmp_path / "prd.md"), "--kind", ""],
                         cwd=repo, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert "`lib/boot.php`" in ran.stdout and "`tests/Unit/RestTest.php`" in ran.stdout


# --- issue-schema.py: the coverage check -----------------------------------------

MAP = {"files": ["includes/rest.php"], "tests": {"tests/Unit/RestTest.php": ["includes/rest.php"]},
       "callers": [["`includes/rest.php`", ["plugin.php"]], ["`dx_rest_boot` (a name)", ["lib/boot.php"], 0]]}


def spec_text(files="- `includes/rest.php`", tests="- C1 → tests/Unit/OtherTest.php", impact_lines=""):
    out = f"### Spec: approach\n\nNarrow it.\n\n### Spec: files\n\n{files}\n\n### Spec: tests\n\n{tests}\n"
    return out + (f"\n### Spec: impact\n\n{impact_lines}\n" if impact_lines else "")


def test_c5_a_spec_that_leaves_a_mapped_caller_or_test_out_is_refused():
    errors = needs(schema, "impact_errors")(spec_text(), MAP)
    assert len(errors) == 3, errors
    joined = "\n".join(errors)
    assert "tests/Unit/RestTest.php" in joined and "a test of `includes/rest.php`" in joined
    assert "plugin.php" in joined and "lib/boot.php" in joined and "a caller of `dx_rest_boot`" in joined


def test_c5_naming_it_in_files_tests_or_an_unchanged_line_lets_it_through():
    needs(schema, "impact_errors")
    named = spec_text("- `includes/rest.php`\n- plugin.php\n- `lib/boot.php::dx_rest_boot`",
                      "- C1 → tests/Unit/RestTest.php")
    assert schema.impact_errors(named, MAP) == []
    excused = spec_text(impact_lines="- What it touches: the route.\n- `plugin.php`: unchanged, it only requires the file.\n"
                                     "- lib/boot.php: unchanged, it calls it the same way.\n"
                                     "- tests/Unit/RestTest.php: unchanged, it reads no answer.")
    assert schema.impact_errors(excused, MAP) == []


def test_c5_an_unchanged_line_without_its_why_does_not_count():
    needs(schema, "impact_errors")
    bare = spec_text("- `includes/rest.php`\n- plugin.php", "- C1 → tests/Unit/RestTest.php", "- lib/boot.php: unchanged,")
    errors = schema.impact_errors(bare, MAP)
    assert len(errors) == 1 and "lib/boot.php" in errors[0]


def test_c5_check_is_unchanged():
    body = PRD + "\n" + spec_text()
    assert schema.check(body, "spec", issue_type="Bug")["ok"] is True


# --- autopilot.py: the Spec's prompt and the `spec` helper ------------------------

def test_c5_the_spec_prompt_carries_the_map_and_what_g3_asks():
    needs(ap, "prompt_spec", "impact")
    prompt = ap.prompt_spec("o/r", 7, PRD, issue_type="Bug", impact="Files it touches:\n- `includes/rest.php`")
    assert "- `includes/rest.php`" in prompt
    assert "unchanged, <why>" in prompt and "Spec: impact" in prompt
    assert "Impact map" not in ap.prompt_spec("o/r", 7, PRD, issue_type="Bug"), "no map, no block"


def test_c5_prompt_spec_builds_and_saves_the_map(tmp_path):
    repo = scratch(tmp_path)
    write(tmp_path, "body.md", PRD)
    io = repo / ".dx-io"
    io.mkdir()
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="7", BODY=str(tmp_path / "body.md"), DX_IO=str(io), LANE="standard",
               KIND="wordpress-plugin")
    for k in ("ANSWERS", "SETTLED"):
        env.pop(k, None)
    ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "prompt", "spec"], cwd=repo, env=env,
                         capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert "`lib/boot.php`" in ran.stdout
    saved = json.loads((io / "impact.json").read_text(encoding="utf-8"))
    assert "lib/boot.php" in {f for e in saved["callers"] for f in e[1]}


def helper(io, text):
    path = io / "spec.md"
    path.write_text(text, encoding="utf-8")
    old = sys.stdout
    import io as _io
    sys.stdout = buf = _io.StringIO()
    try:
        rc = ap.agent_helper(["spec", str(path)], str(io))
    finally:
        sys.stdout = old
    queued = [i for i in ap.read_outbox(os.path.join(str(io), ap.OUTBOX))[0] if i.get("kind") == "spec"]
    return rc, buf.getvalue(), queued


def test_c5_the_spec_helper_refuses_until_the_spec_names_or_excuses_each(tmp_path):
    io = tmp_path / "io"
    io.mkdir()
    (io / "impact.json").write_text(json.dumps(MAP), encoding="utf-8")
    rc, said, queued = helper(io, spec_text())
    assert rc == 1 and said.startswith("No:") and "lib/boot.php" in said and "unchanged, <why>" in said
    assert queued == [], "a refused Spec is not queued"
    rc, said, queued = helper(io, spec_text(impact_lines="- plugin.php: unchanged, it requires the file.\n"
                                                         "- lib/boot.php: unchanged, same call.\n"
                                                         "- tests/Unit/RestTest.php: unchanged, no answer read."))
    assert rc == 0 and len(queued) == 1, said


def test_c5_older_specs_are_skipped_with_no_saved_map(tmp_path):
    io = tmp_path / "io"
    io.mkdir()
    rc, said, queued = helper(io, spec_text())
    assert rc == 0 and len(queued) == 1, said
