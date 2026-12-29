#!/usr/bin/env python3
"""The second review's records of a pull request, read in one place (#1759).

The second review (#1391) of a head is recorded in two places: the
`dx-second-review` comment claude-review.yml's job `second-review` posts on
the pull request (dilux-bot's), and the `Merge verdict` check run
merge-verdict.yml publishes on the head when it ran its own second review
(dilux-gate's). A record counts only when dilux-bot wrote the comment
(autopilot.py BOT_LOGINS, DX_BOT_LOGIN) or dilux-gate's App (org.yml
`identities.gate.id`, autopilot.py gate_app_id) wrote the check run: any
other record, of anyone else, counts as none (C6). From the trusted ones:

  in-force   the record of HEAD: its earliest answered record (#1624: one
             with no answer counts as none), or nothing. One head has one
             second review in force, and what is published and what the
             verdict decides with are that same record (C1, C2).
  earlier    the answered records of other heads, as the second brief
             reads them (EARLIER of scripts/second-review-brief.sh, C3).
  kept       #1759 C4: the asks (`Widens: `/`Controls: `) RECORD answered
             other than `yes` while an earlier trusted record of another
             head answered `yes`, with the head that did: only when the
             file the ask names (the text before its first `: `) is in
             HEAD's tree and has no diff between that head and HEAD (git
             objects, nothing run), and that record's `prd` is the issue's
             current PRD hash (receipts.prd_hash of ISSUE_BODY) and the
             issue is sealed (SEALED=match). No path, the `unknown`
             widening, a commit that cannot be read or a record with no
             `prd`: never kept, so it fails closed. A JSON list.
  publish    RECORD's whole text for the check run that carries it: what
             it found, each ask and its answer, its summary, and the
             record itself (dx-second-review-record), so a refusal can be
             read whole on the pull request (C7) and the record is the
             head's published one (C2).
  record     the record of this job's own second review, from its
             structured ANSWER (autopilot.py second_record) for HEAD, with
             PRD; exit 1 when the model gave no answer.
  prd        the PRD hash of ISSUE_BODY (receipts.prd_hash), "" with none.
  answers    the issue's (ISSUE) comments by those who decide since its
             first `accepted` (deciders.py list answer, then autopilot.py
             settled), for the brief's ANSWERS (C3); nothing when a read
             fails.

Environment: COMMENTS (a JSON file: the pull request's comments, REST),
CHECKS (a JSON file: the `Merge verdict` check runs of its heads, REST,
a list or pages), HEAD, RECORD (a JSON file), ISSUE_BODY, SEALED, ANSWER,
PRD, DX_BOT_LOGIN; for answers GH_TOKEN, GITHUB_REPOSITORY and ISSUE.

  second-review.py --test   self-test
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = _load("autopilot")
autonomy = ap.autonomy

VERDICT = "Merge verdict"
# A record longer than this is no record (a forged one meant to slow the
# verdict down counts as none).
MAX_RECORD = 60000
# The check run's summary holds 65535 characters; the text stays under it.
MAX_PUBLISH = 60000
# How many earlier heads' check runs the workflows read.
EARLIER_HEADS = 20


def bot_logins(env=None):
    env = os.environ if env is None else env
    extra = str(env.get("DX_BOT_LOGIN") or "").strip()
    return tuple(ap.BOT_LOGINS) + ((extra,) if extra else ())


def _parse(text):
    """The first dx-second-review-record of TEXT, a dict with a `sha`, or
    None. Pure."""
    m = ap.SECOND_RECORD.search(str(text or ""))
    if not m or len(m.group(1)) > MAX_RECORD:
        return None
    try:
        record = json.loads(m.group(1))
    except ValueError:
        return None
    if not isinstance(record, dict) or not isinstance(record.get("sha"), str) or not record["sha"]:
        return None
    return record


def runs_of(checks):
    """The check runs, flat, whatever page shape the API gave. Pure."""
    if isinstance(checks, dict):
        return list(checks.get("check_runs") or [])
    out = []
    for c in checks or []:
        if isinstance(c, dict) and "check_runs" in c:
            out.extend(c.get("check_runs") or [])
        elif isinstance(c, list):
            out.extend(runs_of(c))
        elif isinstance(c, dict):
            out.append(c)
    return out


def records(comments, checks, bots, gate_id):
    """The trusted records, oldest first: [{sha, at, source, record}]. A
    comment counts only when BOTS wrote it and it is a dx-second-review
    one; a check run only when it is `Merge verdict`, written by the App
    GATE_ID, and its record is of the run's own head. Anything else is
    none (C6). Pure."""
    try:
        gate = int(str(gate_id).strip())
    except ValueError:
        gate = None
    out = []
    for c in comments if isinstance(comments, list) else []:
        if not isinstance(c, dict):
            continue
        login = ((c.get("user") or {}).get("login") if isinstance(c.get("user"), dict) else None) \
            or ((c.get("author") or {}).get("login") if isinstance(c.get("author"), dict) else None)
        body = str(c.get("body") or "")
        if login not in bots or not body.lstrip().startswith(ap.SECOND_MARK):
            continue
        record = _parse(body)
        if record is not None:
            out.append({"sha": record["sha"], "at": str(c.get("created_at") or c.get("createdAt") or ""),
                        "source": "comment", "record": record})
    for r in runs_of(checks):
        if not isinstance(r, dict) or r.get("name") != VERDICT or gate is None:
            continue
        if not isinstance(r.get("app"), dict) or r["app"].get("id") != gate:
            continue
        record = _parse((r.get("output") or {}).get("summary") if isinstance(r.get("output"), dict) else "")
        if record is None or (r.get("head_sha") and record["sha"] != r.get("head_sha")):
            continue
        out.append({"sha": record["sha"], "at": str(r.get("started_at") or r.get("completed_at") or ""),
                    "source": "check", "record": record})
    return sorted(out, key=lambda e: e["at"])


def answered(entry):
    return not ap.second_unanswered(entry.get("record"))


def in_force(recs, head):
    """The record in force at HEAD: the earliest answered one of HEAD, or
    None. Pure."""
    if not head:
        return None
    return next((e["record"] for e in recs if e["sha"] == head and answered(e)), None)


def earlier(recs, head):
    """The answered records of heads other than HEAD, oldest first. Pure."""
    return [e for e in recs if e["sha"] != head and answered(e)]


def earlier_text(recs, head):
    """earlier, as the brief's EARLIER reads it: one marked record each.
    Pure."""
    return "".join(f"{ap.SECOND_MARK}\n<!-- dx-second-review-record {_dump(e['record'])} -->\n"
                   for e in earlier(recs, head))


def _dump(record):
    # `<` and `>` escaped: no text of the record can close its marker.
    return json.dumps(record, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e")


def ask_path(ask):
    """The file an ask names (#1759 C4): the text after `Widens: ` or
    `Controls: ` up to its first `: `, or "" (no path, the `unknown`
    widening, anything else). Pure."""
    ask = str(ask or "").strip()
    for prefix in (autonomy.ENGINE_WIDENS, autonomy.ENGINE_CONTROLS):
        if ask.startswith(prefix):
            rest = ask[len(prefix):].strip()
            if prefix == autonomy.ENGINE_WIDENS and rest.startswith("unknown"):
                return ""
            path = rest.split(": ", 1)[0].strip()
            return "" if not path or any(ch.isspace() for ch in path) else path
    return ""


def git_unchanged(before, after, path, cwd=None):
    """Whether PATH is in AFTER's tree and has no diff between BEFORE and
    AFTER, read from git's objects. Anything unreadable is False."""
    try:
        there = subprocess.run(["git", "cat-file", "-e", f"{after}:{path}"], cwd=cwd, capture_output=True)
        if there.returncode != 0:
            return False
        same = subprocess.run(["git", "diff", "--quiet", before, after, "--", path], cwd=cwd, capture_output=True)
        return same.returncode == 0
    except OSError:
        return False


def kept(record, recs, head, prd, sealed, unchanged=git_unchanged):
    """#1759 C4: the asks of RECORD (the one in force at HEAD) answered
    other than `yes` that an earlier trusted record of another head
    answered `yes` (every answer under the same ask_key), with that head:
    [{ask, head}]. Only when the ask names a path UNCHANGED(head_then,
    HEAD, path) says did not change, the earlier record's `prd` is PRD
    and the issue is SEALED. [] otherwise. Pure but for UNCHANGED."""
    if not isinstance(record, dict) or not prd or not sealed or not head:
        return []
    asked = record.get("asked") if isinstance(record.get("asked"), dict) else {}
    out = []
    for ask, answer in asked.items():
        if answer == "yes" or not ask_path(ask):
            continue
        key = ap.ask_key(ask)
        for e in reversed(earlier(recs, head)):
            then = e["record"]
            if then.get("prd") != prd:
                continue
            said = then.get("asked") if isinstance(then.get("asked"), dict) else {}
            answers = {v for k, v in said.items() if ap.ask_key(k) == key}
            if answers != {"yes"}:
                continue
            if unchanged(e["sha"], head, ask_path(ask)):
                out.append({"ask": ask, "head": e["sha"]})
                break
    return out


def publish(record):
    """RECORD's whole text, for the check run that carries it (C2, C7).
    Pure."""
    record = record if isinstance(record, dict) else {}
    said = "does not block" if record.get("blocking") is False else "blocks"
    proved = ", ".join(k for k, v in (record.get("proves") or {}).items() if v) or "nothing"
    asked = record.get("asked") if isinstance(record.get("asked"), dict) else {}
    widens = record.get("widens") if isinstance(record.get("widens"), list) else []
    of = lambda v: "asked by the issue" if v == "yes" else "not asked" if v == "no" else "unsure"
    lines = [f"### Second review at {str(record.get('sha') or '')[:7]} · {said}", "",
             f"It finds the tests prove: {proved}."]
    lines += [f"- {ap.one_line(a, 300)}: {of(v)}" for a, v in asked.items()]
    lines += [f"- It widens, as it reads it: {ap.one_line(w, 300)}" for w in widens if isinstance(w, str)]
    lines += ["", ap.one_line(str(record.get("summary") or ""), 1500)]
    marker = f"\n<!-- dx-second-review-record {_dump(record)} -->"
    text = "\n".join(lines)
    return text[:MAX_PUBLISH - len(marker)] + marker


def answers(repo, issue, run=subprocess.run):
    """#1759 C3: the issue's comments by those who decide since its first
    `accepted` (as autopilot.yml's `settle` reads them), or "" when a read
    fails or there is none."""
    def gh(*args, stdin=None):
        done = run(["gh", *args], input=stdin, capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError((done.stderr or "")[:300])
        return done.stdout
    try:
        events = gh("api", f"repos/{repo}/issues/{issue}/events", "--paginate", "--jq",
                    '.[] | select(.event == "labeled" and .label.name == "accepted") | .created_at')
        since = sorted(l for l in events.splitlines() if l.strip())[:1]
        if not since:
            return ""
        comments = json.loads(gh("issue", "view", str(issue), "--repo", repo, "--json", "comments", "--jq",
                                 ".comments | map({body, createdAt, author: {login: .author.login}})") or "[]")
        logins = "\n".join(sorted({str((c.get("author") or {}).get("login") or "") for c in comments}))
        env = dict(os.environ, NUMBER=str(issue), GITHUB_REPOSITORY=repo)
        done = run([sys.executable, os.path.join(HERE, "deciders.py"), "list", "answer"], input=logins,
                   capture_output=True, text=True, env=env)
        if done.returncode != 0:
            return ""
        deciders = [l.strip() for l in done.stdout.splitlines() if l.strip()]
        return ap.settled(comments, deciders, since[0])
    except (RuntimeError, ValueError, OSError, AttributeError, TypeError):
        return ""


def _read_json(name, default):
    path = os.environ.get(name, "")
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.loads(f.read() or "null")
    except ValueError:
        return default


def _recs():
    return records(_read_json("COMMENTS", []), _read_json("CHECKS", []), bot_logins(), ap.gate_app_id())


def _prd(path):
    if not path or not os.path.exists(path):
        return ""
    body = open(path, encoding="utf-8").read()
    if not body.strip():
        return ""
    return _load("receipts").prd_hash(body)


def self_test():
    ok = True

    def check(label, got, want):
        nonlocal ok
        if got != want:
            ok = False
            print(f"FAIL {label}: {got!r} != {want!r}")
        else:
            print(f"ok   {label}")

    head, then = "b" * 40, "a" * 40
    gate = 6345823
    rec = lambda sha, **kw: {"sha": sha, "blocking": False, "proves": {"access": False, "no-way-back": False},
                             "tests": {"access": [], "no-way-back": []}, "widens": [], "asked": {},
                             "summary": "checked", **kw}
    body = lambda r: f"{ap.SECOND_MARK}\n<!-- dx-second-review-record {_dump(r)} -->"
    com = lambda r, login="dilux-bot[bot]", at="2026-12-26T10:00:00Z": {"user": {"login": login}, "body": body(r), "created_at": at}
    run = lambda r, app=gate, at="2026-12-26T11:00:00Z", sha=None: {
        "name": VERDICT, "app": {"id": app}, "head_sha": sha or r["sha"], "started_at": at, "output": {"summary": publish(r)}}
    bots = ("dilux-bot", "dilux-bot[bot]")
    unanswered = {"sha": head, "blocking": True, "proves": {}, "tests": {}, "summary": ""}

    recs = records([com(rec(head, summary="first")), com(rec(head, summary="second"), at="2026-12-26T12:00:00Z")], [], bots, gate)
    check("in-force: the earliest of the head", in_force(recs, head)["summary"], "first")
    recs = records([com(unanswered), com(rec(head, summary="later"), at="2026-12-26T12:00:00Z")], [], bots, gate)
    check("in-force: one with no answer is none", in_force(recs, head)["summary"], "later")
    check("in-force: none of another head", in_force(records([com(rec(then))], [], bots, gate), head), None)
    check("in-force: the gate's check run", in_force(records([], [run(rec(head, summary="gate"))], bots, gate), head)["summary"], "gate")
    check("C6: another's comment is none", records([com(rec(head), login="mallory")], [], bots, gate), [])
    check("C6: another App's check run is none", records([], [run(rec(head), app=15368)], bots, gate), [])
    check("C6: a record of another head in a run is none", records([], [run(rec(then), sha=head)], bots, gate), [])
    check("C6: a comment that is not the review's is none",
          records([{"user": {"login": "dilux-bot"}, "body": "x " + body(rec(head))}], [], bots, gate), [])
    check("earlier: other heads only", [e["sha"] for e in earlier(records([com(rec(then)), com(rec(head))], [], bots, gate), head)], [then])
    check("earlier text: the brief's marker", "dx-second-review-record" in earlier_text(records([com(rec(then))], [], bots, gate), head), True)
    check("publish: round trip", _parse(publish(rec(head, summary="a } --> b"))), rec(head, summary="a } --> b"))
    big = rec(head, summary="s" * 1500, asked={f"Widens: f{i}.yml: x": "no" for i in range(200)})
    check("publish: under the check's limit", len(publish(big)) <= MAX_PUBLISH and _parse(publish(big)) == big, True)

    ask = "Widens: .github/workflows/x.yml: job a gets checks: read"
    check("path: before the first ': '", ask_path(ask), ".github/workflows/x.yml")
    check("path: a control", ask_path("Controls: policy/autonomy.yml"), "policy/autonomy.yml")
    check("path: unknown is none", ask_path("Widens: unknown: whether it widens"), "")
    check("path: words are none", ask_path("Widens: a new job gets write"), "")
    early = records([com(rec(then, prd="P", asked={ask: "yes"}))], [], bots, gate)
    now = rec(head, prd="P", asked={ask: "no"})
    same = lambda a, b, p: True
    check("kept: unchanged and sealed", kept(now, early, head, "P", True, same), [{"ask": ask, "head": then}])
    check("kept: the code changed", kept(now, early, head, "P", True, lambda a, b, p: False), [])
    check("kept: another PRD", kept(now, early, head, "Q", True, same), [])
    check("kept: not sealed", kept(now, early, head, "P", False, same), [])
    check("kept: no prd then", kept(now, records([com(rec(then, asked={ask: "yes"}))], [], bots, gate), head, "P", True, same), [])
    check("kept: an earlier no is none", kept(now, records([com(rec(then, prd="P", asked={ask: "no"}))], [], bots, gate), head, "P", True, same), [])
    check("kept: a yes now needs none", kept(rec(head, asked={ask: "yes"}), early, head, "P", True, same), [])

    with tempfile.TemporaryDirectory() as d:
        g = lambda *a: subprocess.run(["git", *a], cwd=d, capture_output=True, text=True, check=True).stdout.strip()
        g("init", "-q"); g("config", "user.email", "t@t"); g("config", "user.name", "t"); g("config", "commit.gpgsign", "false")
        os.makedirs(os.path.join(d, "w"))
        open(os.path.join(d, "w", "x.yml"), "w").write("a\n"); open(os.path.join(d, "o"), "w").write("1\n")
        g("add", "-A"); g("commit", "-qm", "a"); a = g("rev-parse", "HEAD")
        open(os.path.join(d, "o"), "w").write("2\n"); g("add", "-A"); g("commit", "-qm", "b"); b = g("rev-parse", "HEAD")
        open(os.path.join(d, "w", "x.yml"), "w").write("b\n"); g("add", "-A"); g("commit", "-qm", "c"); c = g("rev-parse", "HEAD")
        check("git: another file changed", git_unchanged(a, b, "w/x.yml", d), True)
        check("git: the file changed", git_unchanged(a, c, "w/x.yml", d), False)
        check("git: a path not in the tree", git_unchanged(a, b, "nope", d), False)
        check("git: a commit not there", git_unchanged("f" * 40, b, "w/x.yml", d), False)
    print("second-review.py: all tests passed" if ok else "second-review.py: FAILED")
    return 0 if ok else 1


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    mode = argv[0] if argv else ""
    head = os.environ.get("HEAD", "")
    if mode == "in-force":
        record = in_force(_recs(), head)
        if record is not None:
            print(json.dumps(record))
        return 0
    if mode == "earlier":
        sys.stdout.write(earlier_text(_recs(), head))
        return 0
    if mode == "kept":
        record = _read_json("RECORD", None)
        print(json.dumps(kept(record, _recs(), head, _prd(os.environ.get("ISSUE_BODY", "")),
                              os.environ.get("SEALED", "") == "match")))
        return 0
    if mode == "publish":
        record = _read_json("RECORD", None)
        if isinstance(record, dict):
            print(publish(record))
        return 0
    if mode == "record":
        record = ap.second_record(_read_json("ANSWER", None), head, os.environ.get("PRD", "") or None)
        if record is None:
            print("The second review's model gave no answer: nothing is recorded.", file=sys.stderr)
            return 1
        print(json.dumps(record))
        return 0
    if mode == "prd":
        print(_prd(os.environ.get("ISSUE_BODY", "")))
        return 0
    if mode == "answers":
        issue = os.environ.get("ISSUE", "")
        if issue.isdigit():
            sys.stdout.write(answers(os.environ.get("GITHUB_REPOSITORY", ""), issue))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
