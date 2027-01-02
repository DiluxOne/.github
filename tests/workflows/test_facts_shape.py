"""An item's facts, as every part of #1984 reads them (#2027): `facts.FACTS`
declares each by name; each is {state, value, at, since} with a state of yes,
no, pending or unknown; what GitHub refused, what failed and what could not
be parsed is `unknown`, never `no`; an acceptance whose adder was not read is
`unknown` for the decider; and policy/waits.yml names only facts."""
import functools
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/facts.py"
sys.path.insert(0, str(Path(__file__).resolve().parent))
NOW, WHEN, REPO = "2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z", "acme/shop"
BODY = "### Problem\n\nIt stops.\n\n### Spec: files\n\na.py\n"
ITEMS = {"issue": 1, "pull request": 2}


@functools.lru_cache(maxsize=1)
def facts():
    assert SCRIPT.exists(), "scripts/facts.py is not there: no reader gives an item's facts"
    spec = importlib.util.spec_from_file_location("facts", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # The settings files, which no read changes, parsed once for all of them.
    mod.deciders.load_yaml = functools.lru_cache(mod.deciders.load_yaml)
    mod.receipts.schema_mod.read_yaml = functools.lru_cache(mod.receipts.schema_mod.read_yaml)
    return mod


def world(issue=None, pull=None, **repo):
    """An accepted issue, 1, and the autopilot's pull request that closes it,
    2, each with what the test changes."""
    facts()
    import fake_github as gh
    head = gh.sha(2)
    one = gh.issue(1, **{"body": BODY, "labels": ["accepted"], "comments": [gh.board_comment({"core_wait": 2})], **(issue or {})})
    two = gh.pull(2, **{"labels": ["autopilot"], "closes": [1], "suites": [{"path": ".github/workflows/ci.yml"}], "comments": [
        gh.board_comment({"decision": "merge", "decision_head": head}, "PullRequest"), gh.review_comment(head)], **(pull or {})})
    return gh.FakeGitHub({REPO: gh.repository([one, two], **{"rules": [{"contexts": ["tests"]}, {"workflows": [".github/workflows/ci.yml"]}],
                                                              "seals": gh.seals(1, BODY), **repo})})


def read(fake, number):
    return facts().read_item(REPO, number, fake.gh, NOW)


def states(found, *names):
    return [found[n]["state"] for n in names]


@pytest.mark.parametrize("kind", ITEMS)
def test_an_items_facts_are_those_of_its_kind_in_one_format(kind):
    mod = facts()
    found = read(world(), ITEMS[kind])
    assert list(found) == [name for name, fact in mod.FACTS.items() if kind in fact.of]
    for name, fact in found.items():
        assert list(fact) == ["state", "value", "at", "since"], name
        assert fact["state"] in ("yes", "no", "pending", "unknown") and fact["at"] == NOW, name
    assert "unknown" not in {f["state"] for f in found.values()}
    assert json.loads(json.dumps(found)) == found


def fields():
    facts()
    import fake_github as gh
    mod = facts()
    # What an item names is read by a query of its own: its fields too.
    asked = mod.ITEM + mod.list_query("issue", True) + "".join([*mod.NAMED_WHOLE, *mod.NAMED_LEAN, mod.LANE, mod.RANGE])
    out = [f"{kind}.{name}" for kind, names in gh.SCHEMA.items() for name in names if name in asked and kind != "Query"]
    return out + ["__typename", "pageInfo", "hasNextPage", "nodes", "edges", "totalCount", "node", "permission", "graphql", "#1", "#2"]


@pytest.mark.parametrize("how", ["refused", "failed", "unparsable"])
def test_what_was_not_read_is_unknown_and_never_a_no(how):
    """Each field of the query in turn, read wrong: a fact says what it said,
    or `unknown` with why. In a whole repository too."""
    import fake_github as gh
    # Longer lists than a first page, so that what follows it is read too.
    talk = [gh.comment(f"word {n}", by="ana") for n in range(30)]
    checks = [{"name": name, "status": "COMPLETED", "conclusion": "SUCCESS"} for name in ["tests", *(f"c{n}" for n in range(120))]]
    mod, fake = facts(), world({"comments": [*talk, gh.board_comment({"core_wait": 2}), *talk]}, {"checks": [*checks, {"name": "unit", "status": "COMPLETED", "conclusion": "FAILURE"}]},
                               main=[{"name": f"m{n}", "status": "COMPLETED", "conclusion": "SUCCESS"} for n in range(250)])
    was = {n: read(fake, n) for n in (1, 2)}
    assert mod.read_repository(REPO, fake.gh, NOW) == was
    met = set()
    for what in fields():
        fake.fail(what, how)
        got = {n: read(fake, n) for n in (1, 2)}
        try:
            whole = mod.read_repository(REPO, fake.gh, NOW)
        except mod.Unread:
            whole = {}
        fake.fail(what, None)
        for found in (got, whole):
            for number, item in found.items():
                for name, fact in item.items():
                    if fact["state"] == "unknown":
                        met.add(name)
                        assert isinstance(fact["value"], str) and fact["value"], (what, name)
                    else:
                        assert fact == was[number].get(name), (what, number, name)
    assert met == set(mod.FACTS), "every fact can be unread"


def test_a_repository_whose_list_cannot_be_read_says_so():
    mod, fake = facts(), world()
    for how in ("refused", "failed", "unparsable", "limited"):
        fake.fail("graphql", how)
        with pytest.raises(mod.Unread):
            mod.read_repository(REPO, fake.gh, NOW)
        assert mod.read_head(REPO, 2, fake.gh) is None
        code, said = mod.read_command(REPO, "", fake.gh, NOW)
        assert code == 1 and said.startswith("nothing could be read"), said
        assert mod.read_command(REPO, "1", fake.gh, NOW)[0] == 1
    assert fake.points == 0 or len(fake.queries) < 20, "a read that fails is not asked for on and on"


def test_the_command_prints_the_facts_as_json():
    mod, fake = facts(), world()
    code, said = mod.read_command(REPO, "2", fake.gh, NOW)
    assert (code, json.loads(said)) == (0, read(fake, 2))
    code, said = mod.read_command(REPO, "", fake.gh, NOW)
    assert (code, sorted(json.loads(said))) == (0, ["1", "2"])
    assert mod.read_command(REPO, "9", fake.gh, NOW)[0] == 1
    import fake_github as gh
    assert mod.read_head(REPO, 2, fake.gh) == gh.sha(2)


def test_an_unread_adder_is_unknown_never_no():
    import fake_github as gh
    accepted = lambda **event: read(world({"events": [{"on": True, "label": "accepted", "by": "boss", "at": WHEN, **event}]}), 1)
    assert states(accepted(), "accepted", "accepted_by_decider") == ["yes", "yes"]
    # A deleted account; an event further back than those read.
    assert states(accepted(by=None), "accepted", "accepted_by_decider") == ["yes", "unknown"]
    others = [{"on": bool(n % 2), "label": "x", "by": "ana", "at": WHEN} for n in range(100)]
    far = read(world({"events": [{"on": True, "label": "accepted", "by": "boss", "at": WHEN}, *others]}), 1)
    assert states(far, "accepted", "accepted_by_decider") == ["yes", "unknown"]
    # Read, and does not decide: that is a no.
    assert states(accepted(by="ana"), "accepted_by_decider") == ["no"]
    # Whose permission may be past those read.
    crowd = {f"user{n}": "READ" for n in range(100)}
    assert states(read(world(collaborators={**crowd, "boss": "ADMIN"}), 1), "accepted_by_decider") == ["unknown"]
    assert gh.WHEN == WHEN


def test_who_decides_is_the_setting_and_the_files_touched():
    decided = lambda **more: read(world(**{"issue": {"events": [{"on": True, "label": "accepted", "by": "ana", "at": WHEN}]},
                                           "collaborators": {"boss": "ADMIN", "ana": "WRITE"}, **more}), 1)["accepted_by_decider"]["state"]
    assert decided() == "no"
    # The autopilot's open pull request's files, then the sealed Spec's.
    assert decided(owners="* @boss\n/docs/ @ana\n", pull={"files": ["docs/a.md"]}) == "yes"
    assert decided(owners="* @boss\n/a.py @ana\n", pull={"closes": []}) == "yes"
    assert decided(owners="* @boss\n/a.py @ana\n", pull={"closes": []}, seals={}) == "no"
    # A person's own pull request never says who decides.
    assert decided(owners="* @boss\n/docs/ @ana\n", pull={"files": ["docs/a.md"], "author": "ana"}) == "no"
    # No CODEOWNERS: anyone who writes.
    assert decided(owners=None) == "yes"


def test_an_acceptance_by_policy_or_not_answered_yet():
    import fake_github as gh
    lane = read(world({"labels": ["lane:x"]}, seals=gh.seals(1, BODY, lane="x")), 1)
    assert states(lane, "accepted", "accepted_by_decider") == ["yes", "yes"] and lane["accepted"]["value"] == {"how": "lane", "by": "x"}
    waits = read(world({"labels": [], "parent": {"number": 9}}, seals={}), 1)
    assert states(waits, "accepted", "accepted_by_decider", "prd_sealed") == ["pending"] * 3
    none = read(world({"labels": []}, seals={}), 1)
    assert states(none, "accepted", "accepted_by_decider", "prd_sealed") == ["no"] * 3


def test_a_sub_issue_the_delegated_lane_sealed_is_accepted_by_it():
    """That lane leaves no decision on the receipts, only the PRD's seal in
    its own words (#2085)."""
    import fake_github as gh
    names = ("accepted", "accepted_by_decider", "prd_sealed")
    sub = lambda by="policy (lane delegated)", lane=None, **more: read(world(
        {"labels": [], "parent": {"number": 9}, **more}, seals={**gh.seals(1, BODY, by=by), **(lane or {})}), 1)
    found = sub()
    assert states(found, *names) == ["yes"] * 3
    assert (found["accepted"]["value"], found["accepted"]["since"]) == ({"how": "lane", "by": "delegated"}, WHEN)
    # The pull request that closes it may go on.
    sealed = gh.seals(1, BODY, by="policy (lane delegated)")
    assert states(read(world({"labels": [], "parent": {"number": 9}}, seals=sealed), 2), "issue_accepted") == ["yes"]
    # Its PRD changed after the seal: that seal accepts nothing.
    assert states(sub(body=BODY.replace("stops", "stops, often")), *names) == ["pending", "pending", "no"]
    # The lane's words are compared whole.
    for by in ("boss", "policy (lane bugfix-reproduced)", "policy (lane delegated) and more", "policy", None):
        assert states(sub(by), *names[:2]) == ["pending"] * 2, by
    # A lane's decision taken back is the last word; without a parent, no lane delegated it.
    back = {"issues/1/lane-20260102T000000Z.json": facts().receipts.lane_decision(1, "delegated", "abc", NOW, None, None, "withdrawn")}
    assert states(sub(lane=back), *names[:2]) == ["no"] * 2
    assert states(sub(parent=None), *names[:2]) == ["no"] * 2


def test_a_seal_and_a_spec_are_told_from_what_changed():
    found = read(world({"body": BODY.replace("stops", "stops, often")}), 1)
    assert [(found[n]["state"], found[n]["value"]) for n in ("prd_sealed", "spec")] == [("no", "changed"), ("yes", "match")]
    found = read(world({"body": BODY + "b.py\n"}), 1)
    assert [(found[n]["state"], found[n]["value"]) for n in ("prd_sealed", "spec")] == [("yes", "match"), ("yes", "changed")]
    assert read(world(seals={}), 1)["prd_sealed"]["state"] == "pending"


def test_a_board_is_the_engines_own_and_not_edited():
    import fake_github as gh
    state = {"asked": WHEN, "infra_retry": {"run": 5, "at": WHEN}, "model_limited": {"reset": 1767312000, "job": "run"}, "rate_limited": 1767312000,
             "round_running": {"url": "u", "at": WHEN}}
    names = ("asked", "infra_failed", "model_limited", "rate_limited", "round_running")
    mine = gh.board_comment(state)
    found = read(world({"comments": [mine]}), 1)
    assert states(found, "board", *names) == ["yes"] * 6
    assert (found["model_limited"]["value"]["reset"], found["asked"]["since"], found["round_running"]["value"]) == ("2026-01-02T00:00:00Z", WHEN, "u")
    # Someone else's, a person of the App's name among them, is no board.
    for by in ("ana", gh.BOT):
        assert states(read(world({"comments": [{**mine, "by": by}]}), 1), "board", *names) == ["yes", *["no"] * 5]
    edited = {**mine, "body": mine["body"].replace('"run":5', '"run":6')}
    assert edited["body"] != mine["body"]
    assert states(read(world({"comments": [edited]}), 1), "board", *names) == ["no", *["unknown"] * 5]
    # One that may lie among the comments not read.
    talk = [gh.comment(f"word {n}", by="ana") for n in range(130)]
    assert states(read(world({"comments": [*talk, mine, *talk]}), 1), "board", *names) == ["unknown"] * 6


def test_boards_and_labels_of_the_fake_are_written_and_read_back():
    fake = world()
    fake.set_board(REPO, 1, asked=WHEN, core_wait=None)
    assert fake.board(REPO, 1) == {"asked": WHEN} and read(fake, 1)["asked"]["state"] == "yes"
    fake.gh(["issue", "edit", "1", "--repo", REPO, "--add-label", "claimed", "--remove-label", "accepted"])
    assert fake.labels(REPO, 1) == ["claimed"]
    found = read(fake, 1)
    assert (found["claimed"]["value"], found["accepted"]["state"], fake.rest) == (facts().org.APP, "no", [])
    board = json.loads(fake.gh(["api", f"repos/{REPO}/issues/1/comments"]))[0]
    fake.gh(["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/{board['id']}", "-f", "body=gone"])
    assert fake.board(REPO, 1) == {} and fake.rest == [f"repos/{REPO}/issues/1/comments"]


def test_what_does_not_exist_yet_or_still_runs_is_pending():
    names = ("checks_finished", "checks_green", "required_started")
    pull = lambda **more: read(world(pull=more), 2)
    assert states(pull(checks=None), *names) == ["pending"] * 3
    assert states(pull(checks=[]), *names) == ["pending"] * 3
    run = lambda name, how: {"name": name, "status": "COMPLETED", "conclusion": how} if how else {"name": name, "status": "QUEUED"}
    assert states(pull(checks=[run("tests", None)]), *names) == ["pending", "pending", "yes"]
    red = pull(checks=[run("tests", "SUCCESS"), run("lint", "FAILURE"), run("e2e", None)])
    assert states(red, *names) == ["pending", "no", "yes"] and red["checks_green"]["value"] == ["lint"]
    old = pull(checks=[{"context": "tests", "state": "PENDING"}])
    assert states(old, *names) == ["pending", "pending", "yes"]
    assert states(pull(checks=[run("lint", "SKIPPED")]), *names) == ["yes", "yes", "pending"]
    # A required workflow: none at the head, one GitHub could not start.
    assert pull(suites=[])["required_started"]["state"] == "pending"
    path = "acme/pipeline/.github/workflows/ci.yml"
    assert pull(suites=[{"path": path}, {"path": path, "conclusion": "STARTUP_FAILURE"}])["required_started"]["state"] == "no"
    assert pull(suites=[{"path": path, "conclusion": "STARTUP_FAILURE"}, {"path": path}])["required_started"]["state"] == "yes"
    assert states(pull(merge_state="UNKNOWN"), "merge_state") == ["pending"]
    assert [states(pull(merge_state=s), "merge_state") for s in ("DIRTY", "BEHIND", "BLOCKED", "UNSTABLE")] == [["no"], ["no"], ["yes"], ["yes"]]


def test_the_review_and_the_decision_are_those_of_the_head():
    import fake_github as gh
    head = gh.sha(2)

    def pull(*comments, **state):
        found = read(world(pull={"comments": [*([gh.board_comment(state, "PullRequest")] if state else []), *comments]}), 2)
        return states(found, "review", "decision")
    assert pull() == ["pending", "pending"]
    assert pull(gh.review_comment(gh.sha(1)), decision="merge", decision_head=gh.sha(1)) == ["pending", "pending"]
    assert pull(gh.review_comment(head, blocking=True), decision="person", decision_head=head) == ["no", "no"]
    assert pull(gh.review_comment(head, said="It did not finish."), decision="wait", decision_head=head) == ["pending", "pending"]
    # A board older than `decision_head`.
    assert pull(gh.review_comment(head), person_merges_head=head) == ["yes", "no"]
    assert pull({**gh.review_comment(head, blocking=True), "by": "ana"}) == ["pending", "pending"]


def test_a_drop_of_the_queue_is_the_last_thing_that_happened():
    drop, back = {"type": "RemovedFromMergeQueueEvent", "reason": "failed_checks", "by": "ana"}, {"type": "AddedToMergeQueueEvent"}
    push = {"type": "HeadRefForcePushedEvent"}
    dropped = lambda *queue, **more: read(world(pull={"queue": list(queue), **more}), 2)
    assert dropped(drop)["dropped"] == {"state": "yes", "value": {"reason": "failed_checks", "by": "ana", "check": None, "untaken": False}, "at": NOW, "since": WHEN}
    assert [dropped(*q)["dropped"]["state"] for q in ((), (drop, back), (drop, push), (back, drop))] == ["no", "no", "no", "yes"]
    queued = dropped(back, queued=WHEN)["queued"]
    assert (queued["state"], queued["since"]) == ("yes", WHEN)


def test_who_holds_an_issue_what_blocks_it_and_its_parts():
    held = lambda issue=None, pull=None: read(world(issue, pull), 1)
    assert states(held({"assignees": ["boss"]}), "held") == ["no"], "who accepted it is assigned, and holds nothing"
    assert held({"assignees": ["boss", "ana"]})["held"]["value"] == {"why": "assigned", "by": "ana"}
    assert states(held({"labels": ["accepted", "good first issue"]}), "held") == ["yes"]
    person = held(pull={"author": "ana", "labels": []})
    assert person["held"]["value"] == {"why": "pull request 2", "by": "ana"} and person["pull_request"]["value"] == [{"item": 2, "autopilot": False, "draft": False}]
    found = held({"blocked_by": [{"number": 3, "closed": True, "reason": "COMPLETED"}, {"number": 4, "closed": True, "reason": "NOT_PLANNED"}, {"number": 5, "repo": "acme/api"}],
                  "parts": [{"number": 6, "closed": True}, {"number": 7}]})
    assert found["blocked"]["value"] == [{"item": 4, "why": "not planned"}, {"item": "acme/api#5", "why": "open"}]
    assert (found["parts_open"]["state"], found["parts_open"]["value"]) == ("yes", [7])
    assert states(held({"blocked_by": [{"number": 3, "closed": True, "reason": "COMPLETED"}]}), "blocked") == ["no"]


def test_a_list_longer_than_was_read_is_unknown_where_the_rest_matters():
    done = [{"number": n, "closed": True, "reason": "COMPLETED"} for n in range(10, 160)]
    found = read(world({"blocked_by": done, "parts": done}), 1)
    assert states(found, "blocked", "parts_open") == ["unknown", "unknown"]
    found = read(world({"parts": [{"number": 9}, *done]}), 1)
    assert states(found, "parts_open") == ["yes"]
    checks = [{"name": f"c{n}", "status": "COMPLETED", "conclusion": "SUCCESS"} for n in range(250)]
    assert states(read(world(pull={"checks": checks}), 2), "checks_finished", "checks_green") == ["unknown", "unknown"]


def test_waits_names_only_facts(tmp_path):
    mod = facts()
    conf = mod.waits()
    assert conf["default"] == 180 and conf["facts"], conf
    assert set(conf["facts"]) <= set(mod.FACTS)
    assert set(conf["tried"]) <= set(mod.FACTS) and conf["tried"]["merge_state"] > conf["facts"]["merge_state"]
    # Red on the default branch too has no longest time; not told, it has.
    assert set(conf.get("unread", {})) <= set(mod.FACTS) and (conf["facts"]["main_red"], conf.get("unread", {}).get("main_red")) == ("none", conf["default"])
    (tmp_path / "waits.yml").write_text("default: 180\nfacts: {}\n", encoding="utf-8")
    assert [mod.waits(str(tmp_path / "waits.yml"))[key] for key in ("tried", "unread")] == [{}, {}], "a policy with no `tried`, nor `unread`, says none"
    assert conf["facts"]["blocked"] == "none" and set(conf["facts"]["model_limited"]) == {"after-reset"}
    for wrong in ("default: 180\nfacts: {nothing_of_it: 5}\n", "default: 180\nfacts: {open: soon}\n", "default: 180\nfacts: {open: {after: 5}}\n",
                  "default: none\nfacts: {}\n", "facts: {}\n", "default: 180\nfacts: {open: 0}\n",
                  "default: 180\nfacts: {}\ntried: {nothing_of_it: 5}\n", "default: 180\nfacts: {}\ntried: {open: none}\n", "default: 180\nfacts: {}\nother: {}\n",
                  "default: 180\nfacts: {}\nunread: {nothing_of_it: 5}\n", "default: 180\nfacts: {}\nunread: {open: none}\n", "default: 180\nfacts: {}\nunread: {open: 0}\n",
                  "default: 180\nfacts: {}\nunread: 5\n"):
        (tmp_path / "waits.yml").write_text(wrong, encoding="utf-8")
        with pytest.raises(ValueError):
            mod.waits(str(tmp_path / "waits.yml"))


def test_the_scripts_job_runs_its_self_test():
    import yaml
    jobs = yaml.safe_load((ROOT / ".github/workflows/pull-request.yml").read_text(encoding="utf-8"))["jobs"]
    assert "python3 scripts/facts.py --test" in [s.get("run") for j in jobs.values() for s in j.get("steps") or []]


def test_a_maintainers_own_bug_is_accepted_by_its_author():
    import fake_github as gh
    own = {"issues/1/prd-1.json": facts().receipts.seal(1, BODY, "boss", "abc", WHEN, how="own-bug")}
    by_bot = [{"on": True, "label": "accepted", "by": gh.BOT + "[bot]", "at": WHEN}]
    found = read(world({"author": "boss", "events": by_bot}, seals=own), 1)
    assert states(found, "accepted", "accepted_by_decider") == ["yes", "yes"] and found["accepted"]["value"] == {"how": "own-bug", "by": "boss"}
    # The label the engine added, with no such seal, is nobody's decision.
    assert states(read(world({"events": by_bot}), 1), "accepted", "accepted_by_decider") == ["yes", "no"]
