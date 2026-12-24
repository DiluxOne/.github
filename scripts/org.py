#!/usr/bin/env python3
"""The organisation's identity, from org.yml (#191).

  ORG          its login on GitHub
  CENTRAL      owner/name of the repository holding its configuration
  APP          its App's slug; BOT the App's login as GitHub shows a commit
               or a comment ("<slug>[bot]"); BOT_ID its user id

  MAINTAINERS  the logins of its maintainers (#568); CATALOGS the catalog
               each kind publishes to

  org.py maintainers   its maintainers, one per line
  org.py bot app|login|id
                       its App's slug, login or id: DX_BOT_APP, DX_BOT_LOGIN
                       or DX_BOT_ID when set, else org.yml's; nothing (and
                       exit 1) when it names none
  org.py publishes-to KIND
                       where the kind KIND publishes a release: its pack's
                       `release.publishes-to`, with `{catalog}` the kind's
                       catalog in org.yml `catalogs`; nothing when none
  org.py attribution   `warn` or `required`: what the conventions check
                       does with a model named as a co-author (#491)
  org.py who-decides   `codeowners` (the default), `acceptor` or
                       `writers`: who steers the autopilot (#588; a
                       repository's exception is repos.yml's, read by
                       scripts/deciders.py)
  org.py test-repo     the organisation's test repository (#563): org.yml
                       `test-repo`, else `<org lowercased>-test`, where the
                       release lane plays the scenarios before `v7` moves
  org.py test-identity [--from-token]
                       the test identity's login (#563, #739): DX_TEST_LOGIN,
                       lowercased, nothing when it is unset; with
                       --from-token, the owner of the token in GH_TOKEN,
                       read from GitHub (`gh api user`); with --check,
                       exit 1 naming the value to set and its URL when
                       DX_TEST_LOGIN is not that owner (the release lane,
                       before it plays)
  org.py pipeline-gates
                       the jobs of the pull request pipeline that decide
                       on a pull request (#754), one per line: org.yml
                       `pipeline-gates`, else conventions, review and
                       auto-merge; the test repository's `pipeline` check
                       needs these alone
  org.py core          the engine's core files (#563, #568), globs, one per
                       line: while an open autopilot pull request touches
                       one, the autopilot starts no other issue whose Spec
                       touches the core
  core_starts(conf)    how many issues that wait on the core may start at
                       once in one repository (#1540): org.yml
                       `core-starts`, 1 when it is absent
  org.py --test        self-test
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path=os.path.join(HERE, "..", "org.yml")):
    """org.yml as data, with yq where it is or PyYAML."""
    import json
    import shutil
    import subprocess
    if shutil.which("yq"):
        return json.loads(subprocess.run(["yq", "-o=json", ".", path], check=True, capture_output=True, text=True).stdout or "{}")
    import yaml
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def app(conf, env):
    """(slug, login, id) of the organisation's App: the calling
    organisation's DX_BOT_APP, DX_BOT_LOGIN and DX_BOT_ID, which every
    shared workflow sets in its env (#197), else org.yml's; none at all
    names no App ("", "", 0), which nothing recognises."""
    bot = conf.get("bot") or {}
    slug = env.get("DX_BOT_APP") or str(bot.get("app") or "")
    return slug, env.get("DX_BOT_LOGIN") or (f"{slug}[bot]" if slug else ""), int(env.get("DX_BOT_ID") or bot.get("id") or 0)


_conf = load()
ORG = _conf["org"]
CENTRAL = _conf["central"]
APP, BOT, BOT_ID = app(_conf, os.environ)
# The private repository security work happens in (#287); "" when none.
SECURITY = str(_conf.get("security") or "")
# Who the organisation's maintainers are and where each kind publishes
# (#568): DiluxOne's own values live here, never in the engine's code.
MAINTAINERS = [str(m) for m in (_conf.get("maintainers") or [])]
CATALOGS = {str(k): str(v) for k, v in (_conf.get("catalogs") or {}).items()}


def publishes_to(value, kind, catalogs=None):
    """A pack's `release.publishes-to` with `{catalog}` resolved (#568): the
    organisation's catalog for the kind (org.yml `catalogs`); "" when it
    names one and the organisation has none."""
    value = str(value or "")
    if "{catalog}" not in value:
        return value
    catalog = (CATALOGS if catalogs is None else catalogs).get(kind, "")
    return value.replace("{catalog}", catalog) if catalog else ""


def pack_publishes_to(kind, root=os.path.join(HERE, "..")):
    if not kind or not all(c.isalnum() or c == "-" for c in kind):
        return ""
    path = os.path.join(root, "kinds", kind, "pack.yml")
    pack = load(path) if os.path.exists(path) else {}
    return publishes_to(((pack or {}).get("release") or {}).get("publishes-to"), kind)


def attribution(conf):
    """org.yml `attribution` (#491): `required` refuses a model named as a
    co-author, `warn` (the default) only warns."""
    mode = conf.get("attribution") or "warn"
    if mode not in ("warn", "required"):
        raise ValueError(f"org.yml `attribution` is `{mode}`: warn or required")
    return mode


def who_decides(conf):
    """org.yml `who-decides` (#588): `codeowners` (the default), `acceptor`
    or `writers`; anything else is an error, never a guess."""
    value = conf.get("who-decides") or "codeowners"
    if value not in ("codeowners", "acceptor", "writers"):
        raise ValueError(f"org.yml `who-decides` is `{value}`: codeowners, acceptor or writers")
    return value


def test_repo(conf):
    """org.yml `test-repo` (#563): the repository of kind `engine-test` the
    release lane plays the scenarios in; absent, `<org lowercased>-test`, so
    another organisation gets its own without changing the engine."""
    value = str(conf.get("test-repo") or "").strip()
    if not value:
        return f"{str(conf.get('org') or '').lower()}-test"
    if "/" in value or not all(c.isalnum() or c in "-_." for c in value):
        raise ValueError(f"org.yml `test-repo` is `{value}`: a repository's name, without its owner")
    return value


TEST_KIND = "engine-test"

# The minutes the release watch reads the canaries' runs before `vN` moves
# (#1445), when org.yml sets none.
CANARY_WATCH_MINUTES = 30
# At most: the canaries' watch runs on App tokens minted at its start, which
# last one hour, and release-watch.yml's job (release-lane.py WATCH_TIMEOUT)
# must hold it and every repository's 30 minutes after it.
CANARY_WATCH_MAX = 40


def canary_watch_minutes(conf):
    """org.yml `release.canary-watch-minutes` (#1445): how long the release
    watch reads every run of the canaries (repos.yml `canary: true`) that
    calls the engine at `@vN-canary` before it moves `vN`; absent,
    CANARY_WATCH_MINUTES. A whole number of 1 to CANARY_WATCH_MAX, else an
    error."""
    value = ((conf or {}).get("release") or {}).get("canary-watch-minutes", CANARY_WATCH_MINUTES)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= CANARY_WATCH_MAX:
        raise ValueError(f"org.yml `release.canary-watch-minutes` is `{value}`: a whole number of minutes, 1 to {CANARY_WATCH_MAX}")
    return value


def test_property(conf):
    """org.yml `test-property` (#748): the custom property of the
    organisation, true on the test repository alone, that the
    required-workflow ruleset excludes (scripts/sync-repos.py rulesets);
    absent, `dx-engine-test`."""
    value = str(conf.get("test-property") or "").strip()
    if not value:
        return "dx-engine-test"
    if not all(c.isalnum() or c in "-_" for c in value):
        raise ValueError(f"org.yml `test-property` is `{value}`: a custom property's name")
    return value


PIPELINE_GATES = ["conventions", "review", "auto-merge"]


def pipeline_gates(conf):
    """org.yml `pipeline-gates` (#754): the jobs of the required workflow
    (org-pull-request.yml) that decide on a pull request, which the test
    repository's `pipeline` check needs alone; absent, conventions, review
    and auto-merge. Anything but a list of job ids is an error."""
    value = conf.get("pipeline-gates")
    if value is None:
        return list(PIPELINE_GATES)
    if not isinstance(value, list) or not value or not all(isinstance(j, str) and j and all(c.isalnum() or c in "-_" for c in j) for j in value):
        raise ValueError(f"org.yml `pipeline-gates` is `{value}`: a list of the required workflow's job ids")
    return [str(j) for j in value]


def test_identity(env=os.environ):
    """The test identity's login (#739): DX_TEST_LOGIN, the owner of its
    token as the release lane read it from GitHub, lowercased; "" when it is
    unset, which is no test identity: nobody is trusted or refused as it.
    The only place a script learns it: no pack writes it."""
    return str(env.get("DX_TEST_LOGIN") or "").strip().lower()


def token_owner(run=None):
    """The login of the token's owner in GH_TOKEN, read from GitHub (#739):
    `gh api user`; "" when GitHub says nothing. `run` takes the argv and
    returns its output (the self-test's)."""
    import subprocess
    if run is None:
        def run(argv):
            return subprocess.run(argv, check=True, capture_output=True, text=True).stdout
    return str(run(["gh", "api", "user", "--jq", ".login"]) or "").strip().lower()


def identity_problem(owner, login, org=None):
    """What stops the release lane before it plays (#739, the maintainer's
    option B): "" when DX_TEST_LOGIN (`login`) is the token's owner
    (`owner`, read from GitHub), else what to set and where. Pure."""
    owner, login = str(owner or "").strip().lower(), str(login or "").strip().lower()
    where = f"https://github.com/organizations/{org or ORG}/settings/variables/actions"
    if not owner:
        return "GitHub names no owner of DX_TEST_TOKEN: check the secret of the `release` environment"
    if login == owner:
        return ""
    said = f"is {login!r}" if login else "is unset"
    return f"DX_TEST_LOGIN {said}, but DX_TEST_TOKEN belongs to {owner!r}: set the organisation variable DX_TEST_LOGIN to {owner} at {where}"


def test_pack(conf=None, root=os.path.join(HERE, "..")):
    """What sets the test repository apart (#563), from its pack
    kinds/engine-test/pack.yml: `identity` (`secret` alone: its login is
    test_identity's, #739), `autopilot`
    (`fixed-change`: no model), `fixed-change`, `core` (its own core globs,
    in place of org.yml's: the engine's paths are never in it), `cleanup`,
    `publishes` and `callers` (the shipped callers it has)."""
    path = os.path.join(root, "kinds", TEST_KIND, "pack.yml")
    pack = (load(path) if os.path.exists(path) else {}) or {}
    return {"identity": dict(pack.get("identity") or {}), "autopilot": pack.get("autopilot"), "fixed-change": pack.get("fixed-change") or {},
            "core": [str(g) for g in (pack.get("core") or [])], "cleanup": pack.get("cleanup"), "publishes": pack.get("publishes"),
            "callers": [str(c) for c in (pack.get("callers") or [])]}


def core(conf):
    """org.yml `core` (#563, #568): the engine's core files, globs from the
    repository's root; none, no core (the autopilot never waits on it)."""
    return [str(g) for g in (conf.get("core") or [])]


def core_starts(conf):
    """org.yml `core-starts` (#1540): the most issues waiting on the core
    that may be starting at once in one repository; absent, 1. Anything but
    a whole number of 1 or more raises ValueError: never a guessed limit."""
    value = conf.get("core-starts", 1)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"org.yml `core-starts` must be a whole number of 1 or more, not {value!r}")
    return value


def core_of(conf, repo, pack=None):
    """The core globs of `repo` (OWNER/NAME): the test repository's are its
    pack's `core` (#563: so the scenario of one change to the core at a time
    can wait there), every other repository's org.yml's."""
    if str(repo).split("/")[-1] == test_repo(conf):
        own = (test_pack(conf) if pack is None else pack).get("core") or []
        if own:
            return list(own)
    return core(conf)


def core_key(path, globs):
    """Which part of the core `path` touches (#694), so two changes wait on
    each other only when they share it: under a glob of one directory per
    owner (`scenarios/*/**`, one per scenario) that
    directory (`scenarios/<id>`); under any other glob the whole core (""),
    as before; None when it touches no core. Pure."""
    import fnmatch
    for g in globs or []:
        if fnmatch.fnmatchcase(str(path), g):
            if g.endswith("/*/**"):
                prefix = g[:-len("/*/**")]
                return f"{prefix}/{str(path)[len(prefix) + 1:].split('/', 1)[0]}"
            return ""
    return None


def hardwired_bot(root=os.path.join(HERE, "..", ".github", "workflows")):
    """Where a shared workflow writes this organisation's App in (#197):
    another organisation calls them with its own App, named by its variables
    DX_BOT_LOGIN, DX_BOT_APP and DX_BOT_ID, which every organisation sets
    (#568: not even as their fallback; only in a comment or a message)."""
    import glob
    import re
    found = []
    if not APP:
        return found
    for path in sorted(glob.glob(os.path.join(root, "*.yml"))):
        text = open(path, encoding="utf-8").read()
        if not re.search(r"^  workflow_call:", text, re.M):
            continue
        for n, line in enumerate(text.split("\n"), 1):
            code = line.strip()
            if code.startswith("#") or re.match(r"(- )?name: ", code):
                continue
            # The slug as a value (quoted, a path, a pattern, a YAML value),
            # not as a word in a message ("opened by dilux-bot").
            if BOT in code or str(BOT_ID) in code or re.search(r"(^|[\"'/?|(@=]|: )" + re.escape(APP) + r"(?![\w-])", code):
                found.append(f"{os.path.basename(path)}:{n}")
    return found


def _refused(fn):
    """Whether `fn()` raises a ValueError."""
    try:
        fn()
    except ValueError:
        return True
    return False


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    check("the central repository is the organisation's", CENTRAL.split("/", 1)[0], ORG)
    check("the bot's login is the App's", BOT, f"{APP}[bot]")
    check("a numeric bot id", BOT_ID > 0, True)
    check("#1445: the canaries' watch time, 30 by default, a whole number of minutes",
          (canary_watch_minutes({}), canary_watch_minutes({"release": {"canary-watch-minutes": 40}}),
           _refused(lambda: canary_watch_minutes({"release": {"canary-watch-minutes": "soon"}})),
           _refused(lambda: canary_watch_minutes({"release": {"canary-watch-minutes": CANARY_WATCH_MAX + 1}}))), (30, 40, True, True))
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".yml", delete=False) as fh:
        fh.write("org: X\ncentral: X/.github\nbot: {app: x-bot, id: 7}\n")
    try:
        check("load: reads an org.yml", load(fh.name)["bot"], {"app": "x-bot", "id": 7})
    finally:
        os.unlink(fh.name)
    conf = {"bot": {"app": "dilux-bot", "id": 1}}
    check("#197: the App from org.yml when no variable is set", app(conf, {}), ("dilux-bot", "dilux-bot[bot]", 1))
    check("#568: an org.yml without an App names none", app({}, {}), ("", "", 0))
    check("#197: the calling organisation's variables win", app(conf, {"DX_BOT_APP": "acme-bot", "DX_BOT_LOGIN": "acme-bot[bot]", "DX_BOT_ID": "7"}), ("acme-bot", "acme-bot[bot]", 7))
    check("#491: attribution defaults to warn", attribution({}), "warn")
    check("#491: attribution required", attribution({"attribution": "required"}), "required")
    try:
        attribution({"attribution": "off"})
        check("#491: an unknown attribution fails", "no error", "ValueError")
    except ValueError:
        check("#491: an unknown attribution fails", "ValueError", "ValueError")
    check("#491: org.yml starts at warn", attribution(_conf), "warn")
    check("C2 (#588): who-decides defaults to codeowners, and takes the three values",
          (who_decides({}), [who_decides({"who-decides": v}) for v in ("codeowners", "acceptor", "writers")]), ("codeowners", ["codeowners", "acceptor", "writers"]))
    try:
        who_decides({"who-decides": "everyone"})
        check("C2 (#588): an unknown who-decides fails", "no error", "ValueError")
    except ValueError:
        check("C2 (#588): an unknown who-decides fails", "ValueError", "ValueError")
    check("C2 (#588): org.yml keeps the default", who_decides(_conf), "codeowners")
    check("C1 (#563): no test-repo is <org>-test", test_repo({"org": "DiluxOne"}), "diluxone-test")
    check("C1 (#563): test-repo: acme-sandbox is acme-sandbox", test_repo({"org": "DiluxOne", "test-repo": "acme-sandbox"}), "acme-sandbox")
    check("C1 (#563): org.yml's test repository", test_repo(_conf), "diluxone-test")
    try:
        test_repo({"org": "X", "test-repo": "Other/x"})
        check("C1 (#563): a test-repo with an owner fails", "no error", "ValueError")
    except ValueError:
        check("C1 (#563): a test-repo with an owner fails", "ValueError", "ValueError")
    check("#748: no test-property is dx-engine-test; org.yml's is its own",
          (test_property({}), test_property({"test-property": "acme-test"}), test_property(_conf)), ("dx-engine-test", "acme-test", "dx-engine-test"))
    try:
        test_property({"test-property": "a b"})
        check("#748: a test-property that is no property's name fails", "no error", "ValueError")
    except ValueError:
        check("#748: a test-property that is no property's name fails", "ValueError", "ValueError")
    check("C3 (#754): no pipeline-gates is conventions, review and auto-merge; org.yml's are those; a list of its own is read",
          (pipeline_gates({}), pipeline_gates(_conf), pipeline_gates({"pipeline-gates": ["conventions", "review"]})),
          (["conventions", "review", "auto-merge"], ["conventions", "review", "auto-merge"], ["conventions", "review"]))
    for bad in ("review", [], ["a b"], [1]):
        try:
            pipeline_gates({"pipeline-gates": bad})
            check(f"C3 (#754): a pipeline-gates of {bad!r} fails", "no error", "ValueError")
        except ValueError:
            check(f"C3 (#754): a pipeline-gates of {bad!r} fails", "ValueError", "ValueError")
    pack = test_pack({"org": "Acme"})
    check("C1 (#739): the pack names the test identity's token, and no login", pack["identity"], {"secret": "DX_TEST_TOKEN"})
    check("C1, C4 (#739): the test identity is DX_TEST_LOGIN, whoever owns the token, lowercased; none when it is unset",
          (test_identity({"DX_TEST_LOGIN": "someone-else"}), test_identity({"DX_TEST_LOGIN": " Someone-Else\n"}), test_identity({}), test_identity({"DX_TEST_LOGIN": ""})),
          ("someone-else", "someone-else", "", ""))
    asked = []
    check("C1, C4 (#739): --from-token is the token's owner as `gh api user` says it",
          (token_owner(lambda argv: asked.append(argv) or "Someone-Else\n"), asked, token_owner(lambda argv: "")),
          ("someone-else", [["gh", "api", "user", "--jq", ".login"]], ""))
    check("#739: the lane plays when DX_TEST_LOGIN is the token's owner, whatever its case",
          (identity_problem("Someone-Else", "someone-else", "Acme"), identity_problem("someone-else", " Someone-Else\n", "Acme")), ("", ""))
    check("#739: a DX_TEST_LOGIN that differs stops the lane, naming the value to set and the URL",
          identity_problem("someone-else", "acme-test-bot", "Acme"),
          "DX_TEST_LOGIN is 'acme-test-bot', but DX_TEST_TOKEN belongs to 'someone-else': set the organisation variable DX_TEST_LOGIN to someone-else at https://github.com/organizations/Acme/settings/variables/actions")
    check("#739: an unset DX_TEST_LOGIN stops it too, and so does a token GitHub names no owner of",
          ("is unset" in identity_problem("someone-else", "", "Acme"), "someone-else at https://" in identity_problem("someone-else", "", "Acme"), "names no owner" in identity_problem("", "someone-else", "Acme")),
          (True, True, True))
    check("#563: the test repository calls no model, is cleaned up and publishes nothing", (pack["autopilot"], pack["cleanup"], pack["publishes"]), ("fixed-change", "after-run", "never"))
    check("#563: no core is none", core({}), [])
    check("#563: org.yml names the engine's core", "scripts/autopilot.py" in core(_conf), True)
    check("#1540: one start on the core at a time unless `core-starts` says more", (core_starts({}), core_starts({"core-starts": 3})), (1, 3))
    check("#563: the test repository's core is its pack's, so its fixed change touches it",
          (core_of({"org": "Acme", "core": ["scripts/autopilot.py"]}, "Acme/acme-test", {"core": ["scenarios/*"]}), test_pack({"org": "Acme"})["core"] != []), (["scenarios/*"], True))
    check("#694: under a glob of one directory each, the core a path touches is its directory; under any other, the whole core",
          (core_key("scenarios/a/1.md", ["scenarios/*/**"]), core_key("scenarios/b/2.md", ["scenarios/*/**"]), core_key("scenarios/x.md", ["scenarios/*/**"]),
           core_key("scripts/autopilot.py", ["scripts/autopilot.py"]), core_key("README.md", ["scripts/*"])), ("scenarios/a", "scenarios/b", None, "", None))
    check("#709: the test repository's core is the directory of core-one-at-a-time alone", test_pack({"org": "Acme"})["core"], ["scenarios/core-one-at-a-time/**"])
    check("#563: any other repository's core is org.yml's", core_of({"org": "Acme", "core": ["scripts/autopilot.py"]}, "Acme/app", {"core": ["scenarios/*"]}), ["scripts/autopilot.py"])
    check("#568: {catalog} is the kind's catalog", publishes_to("{catalog}", "k", {"k": "acme-plugins"}), "acme-plugins")
    check("#568: no catalog for the kind publishes nowhere", publishes_to("{catalog}", "k", {}), "")
    check("#568: a place with no placeholder stays", publishes_to("wordpress.org", "k", {}), "wordpress.org")
    check("#568: the ai-agent-plugin kind publishes to org.yml's catalog", pack_publishes_to("ai-agent-plugin"), CATALOGS.get("ai-agent-plugin", ""))
    check("#568: a kind that is not one publishes nowhere", pack_publishes_to("../x"), "")
    import subprocess

    def bot(field, **env):
        out = subprocess.run([sys.executable, os.path.abspath(__file__), "bot", field], capture_output=True, text=True,
                             env={**{k: v for k, v in os.environ.items() if not k.startswith("DX_BOT_")}, **env})
        return out.stdout.strip(), out.returncode
    mine = app(_conf, {})
    check("#568: `bot` is org.yml's App when no variable is set", (bot("app"), bot("login"), bot("id")),
          ((mine[0], 0), (mine[1], 0), (str(mine[2]), 0)))
    check("#568: `bot` reads the calling organisation's variables first", (bot("login", DX_BOT_LOGIN="acme-bot[bot]"), bot("id", DX_BOT_ID="7"), bot("app", DX_BOT_APP="acme-bot")),
          (("acme-bot[bot]", 0), ("7", 0), ("acme-bot", 0)))
    check("#197, #568: the shared workflows never name the App, not even as a fallback", hardwired_bot(), [])
    print("all tests passed" if not failed else "some tests failed")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["publishes-to"] and len(sys.argv) == 3:
        print(pack_publishes_to(sys.argv[2]))
        sys.exit(0)
    if sys.argv[1:2] == ["bot"] and len(sys.argv) == 3 and sys.argv[2] in ("app", "login", "id"):
        value = dict(zip(("app", "login", "id"), (APP, BOT, BOT_ID or "")))[sys.argv[2]]
        if value:
            print(value)
        sys.exit(0 if value else 1)
    if sys.argv[1:] == ["maintainers"]:
        print("\n".join(MAINTAINERS))
        sys.exit(0)
    if sys.argv[1:] == ["who-decides"]:
        print(who_decides(_conf))
        sys.exit(0)
    if sys.argv[1:] == ["test-repo"]:
        print(test_repo(_conf))
        sys.exit(0)
    if sys.argv[1:] == ["test-identity"]:
        print(test_identity())
        sys.exit(0)
    if sys.argv[1:] == ["test-identity", "--from-token"]:
        login = token_owner()
        print(login)
        sys.exit(0 if login else 1)
    if sys.argv[1:] == ["test-identity", "--check"]:
        try:
            owner = token_owner()
        except Exception:  # a token GitHub refuses names no owner
            owner = ""
        problem = identity_problem(owner, os.environ.get("DX_TEST_LOGIN"))
        print(problem or f"DX_TEST_LOGIN is the owner of DX_TEST_TOKEN, {test_identity()}", file=sys.stderr if problem else sys.stdout)
        sys.exit(1 if problem else 0)
    if sys.argv[1:] == ["pipeline-gates"]:
        print("\n".join(pipeline_gates(_conf)))
        sys.exit(0)
    if sys.argv[1:] == ["core"]:
        print("\n".join(core(_conf)))
        sys.exit(0)
    if sys.argv[1:] == ["attribution"]:
        print(attribution(_conf))
        sys.exit(0)
    sys.exit(self_test() if sys.argv[1:] == ["--test"] else 64)
