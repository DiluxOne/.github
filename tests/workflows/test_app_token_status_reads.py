"""#1339: a job whose script reads `statusCheckRollup` with an App token must
ask that token for `checks: read` and `statuses: read`; in a private
repository GitHub answers `Resource not accessible by integration` without
them (public ones pass, so the gap shows only there). The sweep's token asks
both (C1, C2), nothing else is added (C4), and a guard walks every workflow
and fails naming a job whose token lacks them (C3).

The guard is static: workflows are read with yaml.safe_load, the scripts
with ast (never imported, never run). For each `run:` step whose GH_TOKEN is
an App token's output, the `scripts/<name>.py [subcommand...]` it calls is
followed into the branch of `main` that matches the subcommand
(`argv[:k] == [...]`; the whole module when none does), then every
module-level function and constant that branch reaches, transitively. It
reads the rollup when one of them holds the text `statusCheckRollup`."""
import ast
import importlib.util
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
SCRIPTS = ROOT / "scripts"
SWEEP = WORKFLOWS / "autopilot-sweep.yml"
ROLLUP = "statusCheckRollup"
APP_TOKEN = "actions/create-github-app-token"
TOKEN_REF = re.compile(r"\$\{\{\s*steps\.([\w-]+)\.outputs\.token\s*\}\}")
# A script run by python, its path quoted or not: `python3 .dx-central/scripts/x.py sub`,
# `python3 "$central/scripts/x.py" sub` (never a grep of it, never prose).
CALL = re.compile(r"""\bpython3?\s+(?:-\S+\s+)*["']?[^\s"']*scripts/([\w-]+)\.py["']?([^\n]*)""")
WORD = re.compile(r"[a-z][a-z0-9-]*")


# The static reading -------------------------------------------------------

def _subcommand(rest):
    """The leading plain words after `script.py` on its line: `sweep
    decision-rerun \\` gives ["sweep", "decision-rerun"], `head-gates-failed
    "$head" --own` gives ["head-gates-failed"]."""
    words = []
    for tok in rest.split():
        bare = tok.rstrip(")\"';|&")
        if not WORD.fullmatch(bare):
            break
        words.append(bare)
        if bare != tok:
            break
    return words


def _str_list(node):
    if isinstance(node, ast.List) and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):
        return [e.value for e in node.elts]
    return None


def _argv_lists(test):
    """The subcommands an if's test matches: `argv[:k] == [...]`, `argv ==
    [...]`, `argv[:k] in ([...], [...])`, and argparse's `a.mode == "x"`."""
    for node in ast.walk(test):
        if not (isinstance(node, ast.Compare) and len(node.ops) == 1):
            continue
        left, op, right = node.left, node.ops[0], node.comparators[0]
        is_argv = (isinstance(left, ast.Name) and left.id == "argv") or (
            isinstance(left, ast.Subscript) and isinstance(left.value, ast.Name) and left.value.id == "argv"
            and isinstance(left.slice, ast.Slice) and left.slice.lower is None)
        if is_argv and isinstance(op, ast.Eq) and _str_list(right):
            yield _str_list(right)
        elif is_argv and isinstance(op, ast.In) and isinstance(right, (ast.Tuple, ast.List)):
            yield from (lst for lst in map(_str_list, right.elts) if lst)
        elif (isinstance(left, ast.Attribute) and left.attr == "mode" and isinstance(op, ast.Eq)
              and isinstance(right, ast.Constant) and isinstance(right.value, str)):
            yield [right.value]


# Never followed: the script's own self-test (its fixtures name the rollup),
# and main itself, which a subcommand re-enters only for another subcommand.
NOT_FOLLOWED = {"main", "self_test", "test"}


class Script:
    def __init__(self, path):
        self.tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        self.defs = {}
        for node in self.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.defs[node.name] = node
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Name):
                        self.defs[t.id] = node

    def entry(self, words):
        """The statements the subcommand runs: the body of the first
        top-level `if` of main whose test matches it (never its else), or
        the whole module."""
        main = self.defs.get("main")
        if isinstance(main, ast.FunctionDef) and words:
            for node in main.body:
                if isinstance(node, ast.If) and any(lst == words[:len(lst)] for lst in _argv_lists(node.test)):
                    return node.body
        return [self.tree]

    def reached(self, words):
        """The names of the module-level definitions the entry reaches."""
        seen, todo = set(), list(self.entry(words))
        while todo:
            for node in ast.walk(todo.pop()):
                if isinstance(node, ast.Name) and node.id in self.defs and node.id not in seen | NOT_FOLLOWED:
                    seen.add(node.id)
                    todo.append(self.defs[node.id])
        return seen

    def reads_rollup(self, words):
        def holds(node):
            return any(isinstance(n, ast.Constant) and isinstance(n.value, str) and ROLLUP in n.value for n in ast.walk(node))
        return any(holds(n) for n in self.entry(words)) or any(holds(self.defs[name]) for name in self.reached(words))


def _asks(perm):
    return str(perm or "").strip().lower() in ("read", "write")


def token_asks_status(with_):
    """An App token minted without any permission-* has all the App holds."""
    with_ = with_ or {}
    if not any(str(k).startswith("permission-") for k in with_):
        return True
    return _asks(with_.get("permission-checks")) and _asks(with_.get("permission-statuses"))


def app_tokens(job):
    return {s["id"]: s.get("with") or {} for s in job.get("steps") or []
            if isinstance(s, dict) and s.get("id") and str(s.get("uses", "")).startswith(APP_TOKEN)}


def gaps(workflows_dir, scripts_dir):
    """`<workflow> job `<job>`: ...` for every job that reads the rollup
    with an App token that does not ask checks: read / statuses: read."""
    cache, found = {}, []
    for wf in sorted(Path(workflows_dir).glob("*.y*ml")):
        doc = yaml.safe_load(wf.read_text(encoding="utf-8")) or {}
        for name, job in (doc.get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            tokens = app_tokens(job)
            if not tokens:
                continue
            job_token = TOKEN_REF.search(str((job.get("env") or {}).get("GH_TOKEN", "")))
            for step in job.get("steps") or []:
                if not isinstance(step, dict) or "run" not in step:
                    continue
                ref = TOKEN_REF.search(str((step.get("env") or {}).get("GH_TOKEN", ""))) or job_token
                if not ref or ref.group(1) not in tokens or token_asks_status(tokens[ref.group(1)]):
                    continue
                for script, rest in CALL.findall(str(step["run"])):
                    path = Path(scripts_dir) / f"{script}.py"
                    if not path.exists():
                        continue
                    words = _subcommand(rest)
                    if path not in cache:
                        cache[path] = Script(path)
                    if cache[path].reads_rollup(words):
                        what = " ".join([f"{script}.py", *words])
                        found.append(f"{wf.name} job `{name}`: reads {ROLLUP} ({what}) and its App token does not ask checks: read / statuses: read")
                        break
    return sorted(set(found))


def sweep_job():
    return yaml.safe_load(SWEEP.read_text(encoding="utf-8"))["jobs"]["sweep"]


def step_named(job, name):
    return next(s for s in job["steps"] if s.get("name") == name)


# C1 -------------------------------------------------------------------------

def test_sweep_token_reads_the_checks_of_a_private_repository():
    job = sweep_job()
    step = step_named(job, "Run the merge decision again")
    ref = TOKEN_REF.search(step["env"]["GH_TOKEN"]).group(1)
    with_ = app_tokens(job)[ref]
    # The step reads statusCheckRollup (OPEN_PRS) with this token...
    assert Script(SCRIPTS / "autopilot.py").reads_rollup(["sweep", "decision-rerun"])
    assert "sweep decision-rerun" in step["run"]
    # ...so in a private repository the token must ask both reads.
    assert with_.get("permission-checks") == "read", "the sweep's App token does not ask checks: read"
    assert with_.get("permission-statuses") == "read", "the sweep's App token does not ask statuses: read"


# C2 -------------------------------------------------------------------------

HEAD = "a" * 40


def _autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_status_reads", SCRIPTS / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_private_repositorys_stalled_green_decision_runs_again(tmp_path, monkeypatch):
    """A private repository: GitHub answers the rollup's query only to a
    token that asks checks and statuses (read from the shipped step), and
    the green pull request whose decision stalled has its decision job re-run."""
    job = sweep_job()
    step = step_named(job, "Run the merge decision again")
    with_ = app_tokens(job)[TOKEN_REF.search(step["env"]["GH_TOKEN"]).group(1)]
    assert with_.get("permission-actions") == "write"  # the re-run itself
    reads = token_asks_status(with_)
    fx = tmp_path / "fx"
    fx.mkdir()
    for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/private"), ("DX_BOT_APP", "dilux-bot"),
                 ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("LATEST_REF", "c" * 40)):
        monkeypatch.setenv(k, v)
    for k in ("PR", "NUMBER", "BODY"):
        monkeypatch.delenv(k, raising=False)
    ap = _autopilot()
    node = {"number": 8, "isDraft": False, "headRefOid": HEAD,
            "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {
                "state": "PENDING", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": [
                    {"__typename": "CheckRun", "name": "Review", "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}
    calls = []

    def fake_gh(*args, input_text=None):
        a = [str(x) for x in args]
        calls.append(a)
        if a[:2] == ["api", "graphql"]:
            if not reads:
                raise RuntimeError("GraphQL: Resource not accessible by integration (repository.pullRequests.nodes.0.commits.nodes.0.commit.statusCheckRollup)")
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [node]}}}})
        if a[:1] == ["api"] and a[1].startswith("repos/o/private/actions/runs?"):
            return json.dumps({"workflow_runs": [{"id": 55, "status": "completed", "head_sha": HEAD}]})
        if a[:1] == ["api"] and a[1].startswith("repos/o/private/actions/runs/55/jobs"):
            return json.dumps({"jobs": [{"id": 900, "name": "Pipeline / Auto-merge / Auto-merge decision"}]})
        return ""

    monkeypatch.setattr(ap, "gh", fake_gh)
    assert ap.main(["sweep", "decision-rerun"]) == 0, "the step fails: its token cannot read the private repository's checks"
    assert ["api", "-X", "POST", "repos/o/private/actions/jobs/900/rerun"] in calls, calls


# C3 -------------------------------------------------------------------------

# Jobs that read the rollup with a token short of the two reads before #1339,
# left as they are (#1339 adds no permission but the sweep's): each one
# named here is reported for a maintainer to decide; a new one fails.
KNOWN_GAPS = {
    # needed-a-person.py reads the organisation's pull requests' rollup; its
    # token asks checks: read but not statuses: read.
    "autonomy-digest.yml job `digest`",
}

PEEK = '''
import sys
QUERY = "query { repository { pullRequests { nodes { commits { nodes { commit { statusCheckRollup { state } } } } } } } }"
def rollup():
    return QUERY
def show():
    return rollup()
def labels():
    return "labels"
def main(argv):
    if argv[:1] == ["status"]:
        return show()
    if argv[:1] == ["labels"]:
        return labels()
if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''

LOOKUP = '''
on: workflow_dispatch
jobs:
  short:
    runs-on: ubuntu-latest
    steps:
      - id: bot
        uses: actions/create-github-app-token@0000000000000000000000000000000000000000 # v3
        with:
          permission-issues: read
          permission-checks: read
      - name: Read
        env:
          GH_TOKEN: ${{ steps.bot.outputs.token }}
        run: |
          python3 .dx-central/scripts/peek.py labels
          out=$(python3 "$central/scripts/peek.py" status --all)
  labels-only:
    runs-on: ubuntu-latest
    steps:
      - id: bot
        uses: actions/create-github-app-token@0000000000000000000000000000000000000000 # v3
        with:
          permission-issues: read
      - env:
          GH_TOKEN: ${{ steps.bot.outputs.token }}
        run: python3 scripts/peek.py labels
  asks-both:
    runs-on: ubuntu-latest
    steps:
      - id: bot
        uses: actions/create-github-app-token@0000000000000000000000000000000000000000 # v3
        with:
          permission-checks: read
          permission-statuses: read
      - env:
          GH_TOKEN: ${{ steps.bot.outputs.token }}
        run: python3 scripts/peek.py status
  all-it-holds:
    runs-on: ubuntu-latest
    steps:
      - id: bot
        uses: actions/create-github-app-token@0000000000000000000000000000000000000000 # v3
        with:
          owner: o
      - env:
          GH_TOKEN: ${{ steps.bot.outputs.token }}
        run: python3 scripts/peek.py status
'''


def test_a_job_reading_the_rollup_without_both_reads_fails_naming_it(tmp_path):
    # Shown on a synthetic tree first: only the job whose subcommand reaches
    # the rollup and whose token is short of the two reads is named.
    (tmp_path / "workflows").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "workflows/lookup.yml").write_text(LOOKUP, encoding="utf-8")
    (tmp_path / "scripts/peek.py").write_text(PEEK, encoding="utf-8")
    assert gaps(tmp_path / "workflows", tmp_path / "scripts") == [
        "lookup.yml job `short`: reads statusCheckRollup (peek.py status) and its App token does not ask checks: read / statuses: read"]
    # Then the shipped workflows: none but the known ones.
    shipped = gaps(WORKFLOWS, SCRIPTS)
    found = [g for g in shipped if not any(g.startswith(k + ":") for k in KNOWN_GAPS)]
    assert found == [], "\n".join(found)
    # A known one fixed comes off the list, so it is never let back in.
    stale = [k for k in KNOWN_GAPS if not any(g.startswith(k + ":") for g in shipped)]
    assert stale == [], f"no longer a gap, take it off KNOWN_GAPS: {stale}"


# C4 -------------------------------------------------------------------------

def _permissions(with_):
    return {k: str(v).strip() for k, v in with_.items() if str(k).startswith("permission-")}


def test_only_the_two_reads_are_added_on_the_sweeps_token():
    jobs = yaml.safe_load(SWEEP.read_text(encoding="utf-8"))["jobs"]
    # The sweep's token: the four it had, plus checks and statuses read.
    assert _permissions(app_tokens(jobs["sweep"])["bot"]) == {
        "permission-actions": "write", "permission-contents": "write", "permission-issues": "write",
        "permission-pull-requests": "write", "permission-checks": "read", "permission-statuses": "read"}
    # The workflow's other tokens, as they were.
    assert _permissions(app_tokens(jobs["dispatch"])["bot"]) == {"permission-actions": "write", "permission-metadata": "read"}
    assert _permissions(app_tokens(jobs["repos"])["bot"]) == {
        "permission-issues": "read", "permission-pull-requests": "read", "permission-metadata": "read"}
    # One token per job, the repository it sweeps alone; and, for a split
    # among a family (#1369), the list read, every repository's metadata
    # read, and one scoped to the family that orders its parts.
    assert {n: list(app_tokens(j)) for n, j in jobs.items() if app_tokens(j)} == {
        "dispatch": ["bot"], "repos": ["bot"], "pool": ["bot"], "sweep": ["bot", "famlist", "fammeta", "famsweep"]}
    fam = app_tokens(jobs["sweep"])
    # #1439: the runner pool, read once per sweep across the organisation:
    # runs and jobs, nothing else.
    pool = app_tokens(jobs["pool"])["bot"]
    assert _permissions(pool) == {"permission-actions": "read", "permission-metadata": "read"} and "repositories" not in pool
    assert _permissions(fam["famlist"]) == {"permission-contents": "read"} and fam["famlist"]["repositories"] == ".families"
    assert _permissions(fam["fammeta"]) == {"permission-metadata": "read"} and "repositories" not in fam["fammeta"]
    assert _permissions(fam["famsweep"]) == {"permission-issues": "write", "permission-contents": "read", "permission-pull-requests": "read",
                                             "permission-checks": "read", "permission-actions": "read"}
    assert fam["famsweep"]["repositories"] == "${{ steps.famnames.outputs.names }}"
    assert app_tokens(jobs["sweep"])["bot"]["repositories"] == "${{ steps.where.outputs.name }}"
