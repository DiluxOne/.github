"""repos.yml's one entry per repository (#562), read the same way everywhere.

Each repository of `repos:` holds everything the organisation says of it:
`kinds`, `project` (its public Project's number), `design-system`, `repro`,
`merge-queue`, `pre-pr`, `who-decides` (#588), `dependabot`, `callers` (the values of its
callers' inputs, over `callers: defaults`), `required-checks` (#842), `agents` (#1303),
`behaviour-description` (#2039), `decision-engine` (#2029),
`code-owners` (#2027: lines its CODEOWNERS has after the shared ones, `files_of`) and
`canary` (#1445: `true` on one or two repositories that get a release first,
`canaries(conf)`; `canary_problems` refuses more, or the test repository,
the central one or one with no workflows). `entry(conf, name)` is that
entry; `value(conf, name, key)` one attribute of it. A repos.yml of the
older shape, with a top-level map per attribute keyed by repository (an
organisation's own repos.yml laid over this one, scripts/config-overlay.sh,
may still be one), is read too, the entry winning; `repos-config.py check`
refuses that shape here.
"""

# The attributes an entry holds, beside `kinds`; each was a top-level map
# keyed by repository before #562 (`project` was `projects`).
ATTRIBUTES = ("project", "design-system", "repro", "merge-queue", "pre-pr", "who-decides", "dependabot", "callers", "required-checks", "agents", "instruction-coherence", "behaviour-description",
              "decision-engine", "canary", "code-owners")
CODEOWNERS = ".github/CODEOWNERS"
# The most canaries a release goes to first (#1445).
MAX_CANARIES = 2
LEGACY = {"project": "projects", "design-system": "design-system", "repro": "repro",
          "merge-queue": "merge-queue", "pre-pr": "pre-pr", "dependabot": "dependabot"}


def entry(conf, name):
    """Repository NAME's entry in repos.yml, {} when it has none."""
    conf = conf if isinstance(conf, dict) else {}
    repos = conf.get("repos") if isinstance(conf.get("repos"), dict) else {}
    own = repos.get(name) if isinstance(repos.get(name), dict) else {}
    out = {}
    for key, old in LEGACY.items():
        legacy = conf.get(old)
        if isinstance(legacy, dict) and name in legacy:
            out[key] = legacy[name]
    out.update(own)
    return out


def value(conf, name, key, default=None):
    """One attribute of repository NAME's entry, DEFAULT when unset."""
    found = entry(conf, name)
    return found[key] if key in found else default


def names_with(conf, key):
    """{name: value} of every repository whose entry sets KEY."""
    repos = conf.get("repos") if isinstance(conf.get("repos"), dict) else {}
    legacy = conf.get(LEGACY.get(key, "")) if isinstance(conf.get(LEGACY.get(key, "")), dict) else {}
    out = {}
    for name in list(repos) + [n for n in legacy if n not in repos]:
        found = entry(conf, name)
        if key in found:
            out[name] = found[key]
    return out


def files_of(conf, name):
    """{path: text} of the shared files repository NAME carries: repos.yml's
    `files`, with the lines its entry's `code-owners` declares (#2027) at the
    end of its CODEOWNERS, where GitHub lets the last rule that matches win.
    The one answer for what the sync writes, what the drift check and the
    lane compare with, and when a run is stale. Pure."""
    files = conf.get("files") if isinstance(conf, dict) else None
    out = dict(files) if isinstance(files, dict) else {}
    own = value(conf, name, "code-owners")
    if own and isinstance(out.get(CODEOWNERS), str):
        out[CODEOWNERS] += "\n# This repository's own lines (its `code-owners` in repos.yml).\n" + "".join(f"{line}\n" for line in own)
    return out


def canaries(conf):
    """The repositories a release reaches first (#1445): those whose entry
    says `canary: true`, sorted. Their callers call the engine at
    `@vN-canary` (scripts/sync-repos.py), which the release lane moves
    before `vN`."""
    return sorted(n for n, v in names_with(conf if isinstance(conf, dict) else {}, "canary").items() if v is True)


def canary_problems(conf, test_repo, central=".github"):
    """What is wrong with the canaries (#1445): a `canary` that is not true
    or false, more than MAX_CANARIES, or one that is the test repository
    (whose callers sit at `@vN-next` while the lane plays), the central
    repository (whose callers change by hand) or one repos.yml
    `no-workflows` names. Pure."""
    conf = conf if isinstance(conf, dict) else {}
    out = [f"repos.{n}.canary: {v!r} is not true or false" for n, v in sorted(names_with(conf, "canary").items()) if not isinstance(v, bool)]
    named = canaries(conf)
    if len(named) > MAX_CANARIES:
        out.append(f"repos.yml names {len(named)} canaries ({', '.join(named)}): one or two at most")
    none = set(conf.get("no-workflows") or [])
    for n in named:
        if n == test_repo:
            out.append(f"repos.{n}.canary: the test repository is never a canary: its callers sit at the candidate while the lane plays")
        elif n == central:
            out.append(f"repos.{n}.canary: the central repository is never a canary: its callers change by hand")
        elif n in none:
            out.append(f"repos.{n}.canary: `no-workflows` names it: it calls no engine to get a release first")
    return out


def slug_of(name):
    """A repository's slug: its name without the `-wordpress` ending."""
    return name[:-len("-wordpress")] if name.endswith("-wordpress") else name


def caller_values(conf, name):
    """{input: value} a caller of repository NAME is written with (#562):
    repos.yml `callers: defaults`, `{slug}` and `{SLUG}` filled in, under
    its entry's `callers`, which wins."""
    defaults = (conf.get("callers") or {}).get("defaults") if isinstance(conf.get("callers"), dict) else None
    slug = slug_of(name)
    out = {}
    for key, v in (defaults if isinstance(defaults, dict) else {}).items():
        out[key] = v.replace("{slug}", slug).replace("{SLUG}", slug.upper().replace("-", "_")) if isinstance(v, str) else v
    own = value(conf, name, "callers")
    out.update(own if isinstance(own, dict) else {})
    return out


def self_test(check):
    conf = {"repos": {"a": {"kinds": [], "project": 3, "pre-pr": False}, "b": {"kinds": []}}}
    check("entry: the repository's own", entry(conf, "a"), {"kinds": [], "project": 3, "pre-pr": False})
    check("entry: none for a name repos.yml lacks", entry(conf, "z"), {})
    check("value: an attribute, else the default", (value(conf, "a", "project"), value(conf, "b", "project", 0)), (3, 0))
    old = {"repos": {"a": {"kinds": [], "repro": False}}, "projects": {"a": 1, "c": 2}, "repro": {"a": {"ways": {}}}}
    check("the older shape is read, the entry winning", (value(old, "a", "project"), value(old, "a", "repro")), (1, False))
    check("names_with: every repository setting it", names_with(old, "project"), {"a": 1, "c": 2})
    values = {"callers": {"defaults": {"slug": "{slug}", "version-constant": "{SLUG}_VERSION", "dry-run": False}},
              "repos": {"diluxone-mail-wordpress": {"kinds": [], "callers": {"dry-run": True}}}}
    check("caller_values: the defaults, the slug from the name, the entry winning",
          caller_values(values, "diluxone-mail-wordpress"), {"slug": "diluxone-mail", "version-constant": "DILUXONE_MAIL_VERSION", "dry-run": True})
    shared = {"files": {CODEOWNERS: "* @o\n", "x": "y"}, "repos": {"a": {"kinds": [], "code-owners": ["/s.py @o"]}, "b": {"kinds": []}}}
    check("#2027 files_of: the shared files, and a repository's own CODEOWNERS lines after them",
          (files_of(shared, "a")[CODEOWNERS].splitlines()[::3], files_of(shared, "a")["x"], files_of(shared, "b") == shared["files"], files_of({}, "a")),
          (["* @o", "/s.py @o"], "y", True, {}))
    two = {"repos": {"a": {"kinds": [], "canary": True}, "b": {"kinds": []}}}
    check("#1445 canaries: those with canary: true", (canaries(two), canary_problems(two, "t")), (["a"], []))
    three = {"repos": {n: {"kinds": [], "canary": True} for n in ("a", "b", "c")}, "no-workflows": ["c"]}
    check("#1445 canary_problems: more than two, the test repository, one with no workflows",
          [p.split(":")[0] for p in canary_problems(dict(three, repos=dict(three["repos"], t={"kinds": [], "canary": True})), "t")],
          ["repos.yml names 4 canaries (a, b, c, t)", "repos.c.canary", "repos.t.canary"])
