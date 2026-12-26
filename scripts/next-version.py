#!/usr/bin/env python3
"""The next version of a repository, from the labels of what merged.

Deterministic and auditable: nothing here reads a commit message or asks a
model. The last release is the highest tag shaped X.Y.Z (or <prefix>X.Y.Z with
--tag-prefix, `v` for this repository). Every pull request
merged into the base branch after it carries a `type:*` label the review set
(or a person corrected) and, optionally, a `version:major|minor|patch` label a
person set to force the bump. The bump is the largest one asked for:

    version:major, type:breaking -> major
    version:minor, type:feat     -> minor
    version:patch, type:fix|perf -> patch
    anything else                -> no release pending

A development build carries the version that is coming, `<next>-dev.<N>`,
where N counts the commits on the base branch since the last tag. When nothing
is pending the coming version is the next patch, because a release, when it
comes, is at least that; `pending` says which case it is.

With --with-pull N the labels of pull request N count as if it had merged:
the checks of an open pull request (the one that releases, above all) see
the version it will release once it merges, its own version:* label included.

In the engine (org.yml `central`, with --tag-prefix v, #1732) a major means
only that a caller must change something (docs/versioning.md), and a pull
request that closes only Bugs and adds nothing a caller can use is a patch,
whatever its type:* label but type:breaking, which stays a major (a version:*
label still wins): each pull request
read from GitHub also carries `closes`, the Types of the issues it closes
(one GraphQL query each), and, when every one is a Bug, `adds`, whether
scripts/engine-api.py finds an addition between its merge commit's first
parent and its merge commit in the local git. A read that fails is missing,
and a pull request missing either counts by its labels, as everywhere else.

With --pulls-from FILE (or DX_PULLS naming a file that exists) the pull
requests are read from FILE instead of GitHub, which --save-pulls FILE
wrote: the autopilot's agent works with a token that reads the repository
and not its pull requests, so the job that holds the key saves them into
what the agent reads, and `make pre-pr` finds them there (#585). Only their
numbers, labels and merges cross; the tags still come from GitHub.

    next-version.py [--repo OWNER/REPO] [--base main] [--tag-prefix v] [--exclude-tag X.Y.Z] [--with-pull N] [--pulls-from FILE] [--json]
    next-version.py [--repo OWNER/REPO] [--base main] --save-pulls FILE
    next-version.py --test

Needs `gh` logged in (or GH_TOKEN). Exit 0 with the answer, 2 on a bad
argument, 1 when GitHub could not be read, a pull request carries a
`version:*` label that is not major, minor or patch, or FILE lists another
repository's or branch's pull requests: a version is never guessed.
"""

import argparse
import json
import os
import re
import subprocess
import sys

RELEASE_TAG = r"^(\d+)\.(\d+)\.(\d+)$"
BUMP_OF_TYPE = {"breaking": "major", "feat": "minor", "fix": "patch", "perf": "patch"}
RANK = {"none": 0, "patch": 1, "minor": 2, "major": 3}


def parse(tag, prefix=""):
    """(major, minor, patch) of a <prefix>X.Y.Z tag, or None."""
    tag = tag or ""
    if not tag.startswith(prefix):
        return None
    m = re.match(RELEASE_TAG, tag[len(prefix):])
    return tuple(int(x) for x in m.groups()) if m else None


def bump_of(labels):
    """The bump one pull request asks for, from its labels.

    A version:* label set by a person wins over the review's type:*.
    """
    forced = [l[len("version:"):] for l in labels if l.startswith("version:")]
    for b in forced:
        if b not in ("major", "minor", "patch"):
            raise ValueError("the label version:%s is not version:major, version:minor or version:patch" % b)
    if forced:
        return max(forced, key=RANK.__getitem__)
    types = [l[len("type:"):] for l in labels if l.startswith("type:")]
    return max((BUMP_OF_TYPE.get(t, "none") for t in types), key=RANK.__getitem__, default="none")


def engine_bump(labels, closes, adds):
    """The bump one pull request of the engine asks for (#1732): a
    version:* label wins; else one that closes at least one issue, every one
    a Bug, and adds nothing a caller can use (`adds` False) is a patch,
    whatever its type:* but type:breaking: a change marked breaking asks a
    caller to change something, so it stays a major; else its labels
    decide, as bump_of. `closes` or `adds` None (not read) falls back to
    bump_of."""
    if any(l.startswith("version:") for l in labels) or "type:breaking" in labels:
        return bump_of(labels)
    if closes and adds is False and all(t == "Bug" for t in closes):
        return "patch"
    return bump_of(labels)


def is_engine(repo, prefix):
    """Whether `repo` is the engine: org.yml `central`, tagged vX.Y.Z."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import org  # noqa: E402  the organisation's central repository
    return prefix == "v" and (repo or "").lower() == org.CENTRAL.lower()


def apply(version, bump):
    major, minor, patch = version
    if bump == "major":
        return (major + 1, 0, 0)
    if bump == "minor":
        return (major, minor + 1, 0)
    if bump == "patch":
        return (major, minor, patch + 1)
    return version


def decide(last, pulls, commits_since):
    """The answer, from data only. `pulls` is [(number, [labels])], or
    [(number, [labels], {"closes": .., "adds": ..})] for the engine's."""
    per_type = {}
    bump = "none"
    for pull in pulls:
        number, labels = pull[0], pull[1]
        extra = pull[2] if len(pull) > 2 else None
        try:
            b = engine_bump(labels, extra.get("closes"), extra.get("adds")) if extra else bump_of(labels)
        except ValueError as e:
            raise ValueError("#%d: %s" % (number, e))
        per_type.setdefault(b, []).append(number)
        if RANK[b] > RANK[bump]:
            bump = b
    pending = bump != "none"
    nxt = apply(last, bump if pending else "patch")
    fmt = lambda v: "%d.%d.%d" % v
    return {
        "last": fmt(last),
        "bump": bump,
        "pending": pending,
        "next": fmt(nxt),
        "dev": "%s-dev.%d" % (fmt(nxt), commits_since),
        "commits_since": commits_since,
        "pulls": {k: sorted(v) for k, v in per_type.items()},
    }


def with_pull(pulls, number, labels):
    """`pulls` with an open pull request's labels counted as if it had
    merged; a pull request already among them counts once."""
    if number in {p[0] for p in pulls}:
        return pulls
    return sorted(pulls + [(number, labels)])


def gh(*args):
    out = subprocess.run(["gh", *args], capture_output=True, text=True)
    if out.returncode != 0:
        sys.stderr.write(out.stderr)
        sys.exit(1)
    return out.stdout


def list_pulls(repo, base, state="closed"):
    """The pull requests into `base`, with only what decides a version."""
    pages = json.loads(gh("api", "repos/%s/pulls?state=%s&base=%s&per_page=100" % (repo, state, base), "--paginate", "--slurp"))
    return [{"number": p["number"], "merged_at": p.get("merged_at"), "merge_commit_sha": p.get("merge_commit_sha"),
             "labels": [l["name"] for l in p["labels"]]} for page in pages for p in page]


def saved(repo, base, pulls):
    """What --save-pulls writes: the pull requests and whose they are."""
    return {"repo": repo, "base": base, "pulls": pulls}


def load_pulls(path, repo, base):
    """The pull requests --save-pulls wrote into `path`, for `repo` and
    `base` only: another one's would give another version."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if (data.get("repo"), data.get("base")) != (repo, base):
        raise ValueError("%s lists the pull requests of %s into %s, not of %s into %s"
                         % (path, data.get("repo"), data.get("base"), repo, base))
    return data["pulls"]


def merged_since(listed, shas, merged_after):
    """[(number, [labels])] of what merged after the last release: by its
    merge commit when compare listed them all, else by date."""
    pulls = []
    for p in listed:
        if not p.get("merged_at"):
            continue
        if shas is not None:
            if p.get("merge_commit_sha") not in shas:
                continue
        elif merged_after and not p["merged_at"] > merged_after:
            # Past what compare lists: by date, strictly after the tag's commit.
            continue
        if "closes" in p or "adds" in p:
            pulls.append((p["number"], p["labels"], {"closes": p.get("closes"), "adds": p.get("adds")}))
        else:
            pulls.append((p["number"], p["labels"]))
    return sorted(pulls, key=lambda x: x[0])


CLOSES = """query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) { pullRequest(number: $number) {
    closingIssuesReferences(first: 50) { nodes { issueType { name } } } } } }"""


def closes_of(repo, number):
    """The Types of the issues pull request `number` closes (None for an
    issue with no Type), or None when GitHub could not be read: never an
    error, the pull request then counts by its labels."""
    owner, name = repo.split("/", 1)
    out = subprocess.run(["gh", "api", "graphql", "-f", "query=" + CLOSES, "-f", "owner=" + owner, "-f", "name=" + name,
                          "-F", "number=%d" % number], capture_output=True, text=True)
    if out.returncode != 0:
        return None
    try:
        nodes = json.loads(out.stdout)["data"]["repository"]["pullRequest"]["closingIssuesReferences"]["nodes"]
        return [(n.get("issueType") or {}).get("name") for n in nodes]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def adds_of(root, sha):
    """Whether merge commit `sha` adds to the engine's surface against its
    first parent (scripts/engine-api.py), or None when the commit is not in
    the local git at `root`."""
    if not sha:
        return None
    ok = subprocess.run(["git", "-C", root, "rev-parse", "--verify", "--quiet", "%s^1^{commit}" % sha], capture_output=True, text=True)
    if ok.returncode != 0:
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location("engine_api", os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine-api.py"))
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    return api.adds(root, sha + "^1", sha)


def with_engine_fields(listed, closes, adds):
    """`listed` with `closes` (closes(number)) on each merged pull request,
    and `adds` (adds(merge sha)) on those whose closed issues are all Bugs:
    the surface is compared only where it can make a patch. A field read as
    None is left out, so that pull request counts by its labels."""
    out = []
    for p in listed:
        p = dict(p)
        if p.get("merged_at"):
            c = closes(p["number"])
            if c is not None:
                p["closes"] = c
                if c and all(t == "Bug" for t in c):
                    a = adds(p.get("merge_commit_sha"))
                    if a is not None:
                        p["adds"] = a
        out.append(p)
    return out


def read_github(repo, base, prefix, exclude=None, listed=None, engine=False):
    """The facts from GitHub. `exclude` is a tag to leave out of the search
    for the last release: the one being released right now, when it exists.
    `listed`, when given, are the pull requests (list_pulls), not read here."""
    tags = json.loads(gh("api", "repos/%s/tags" % repo, "--paginate", "--slurp"))
    versions = [v for page in tags for v in (parse(t["name"], prefix) for t in page if t["name"] != exclude) if v]
    last = max(versions) if versions else (0, 0, 0)
    if versions:
        compare = json.loads(gh("api", "repos/%s/compare/%s%d.%d.%d...%s" % ((repo, prefix) + last + (base,))))
        commits_since = int(compare["ahead_by"])
        shas = {c["sha"] for c in compare["commits"]}
        # compare lists at most 250 commits; past that the count is still
        # right, and the pull requests are then taken by merge date alone.
        shas = shas if len(shas) == commits_since else None
        merged_after = compare["base_commit"]["commit"]["committer"]["date"]
    else:
        # No release yet: every merged pull request counts, and N counts
        # every commit on the branch (the last page number at one per page).
        head = gh("api", "-i", "repos/%s/commits?sha=%s&per_page=1" % (repo, base))
        m = re.search(r'[?&]page=(\d+)>; rel="last"', head)
        commits_since = int(m.group(1)) if m else 1
        shas, merged_after = None, None
    if listed is None:
        listed = list_pulls(repo, base)
        if engine:
            # Only what merged since the last release is read further.
            since = {n for n, *_ in merged_since(listed, shas, merged_after)}
            mine = [p for p in listed if p["number"] in since]
            listed = with_engine_fields(mine, lambda n: closes_of(repo, n), lambda sha: adds_of(os.getcwd(), sha))
    return last, merged_since(listed, shas, merged_after), commits_since


def self_test():
    import unittest

    class T(unittest.TestCase):
        def test_parse(self):
            self.assertEqual(parse("1.2.3"), (1, 2, 3))
            self.assertIsNone(parse("v1.2.3"))
            self.assertEqual(parse("v1.2.3", "v"), (1, 2, 3))
            self.assertIsNone(parse("1.2.3", "v"))
            self.assertIsNone(parse("1.2.3-rc1"))
            self.assertIsNone(parse("1.2"))

        def test_bump_of(self):
            self.assertEqual(bump_of(["type:feat", "risk:low"]), "minor")
            self.assertEqual(bump_of(["type:fix"]), "patch")
            self.assertEqual(bump_of(["type:perf"]), "patch")
            self.assertEqual(bump_of(["type:breaking"]), "major")
            self.assertEqual(bump_of(["type:docs"]), "none")
            self.assertEqual(bump_of([]), "none")
            self.assertEqual(bump_of(["type:docs", "version:major"]), "major")
            self.assertEqual(bump_of(["type:breaking", "version:patch"]), "patch")
            with self.assertRaises(ValueError):
                bump_of(["version:nonsense", "type:breaking"])

        def test_decide(self):
            d = decide((1, 0, 0), [(4, ["type:test"]), (5, ["type:ci"]), (6, ["type:ci"])], 3)
            self.assertEqual((d["bump"], d["pending"], d["next"], d["dev"]), ("none", False, "1.0.1", "1.0.1-dev.3"))
            d = decide((1, 0, 0), [(7, ["type:feat"]), (8, ["type:fix"])], 5)
            self.assertEqual((d["bump"], d["next"], d["dev"]), ("minor", "1.1.0", "1.1.0-dev.5"))
            self.assertEqual(d["pulls"], {"minor": [7], "patch": [8]})
            d = decide((1, 0, 0), [(7, ["type:feat"]), (9, ["type:docs", "version:major"])], 2)
            self.assertEqual(d["next"], "2.0.0")
            d = decide((2, 3, 4), [(1, ["type:fix"])], 1)
            self.assertEqual(d["next"], "2.3.5")
            d = decide((0, 0, 0), [], 0)
            self.assertEqual((d["last"], d["next"], d["dev"]), ("0.0.0", "0.0.1", "0.0.1-dev.0"))

        def test_with_pull(self):
            merged = [(3, ["type:feat"])]
            self.assertEqual(decide((2, 0, 0), with_pull(merged, 9, ["version:major"]), 4)["next"], "3.0.0")
            self.assertEqual(decide((2, 0, 0), with_pull(merged, 9, ["type:chore"]), 4)["next"], "2.1.0")
            self.assertEqual(with_pull(merged, 3, ["version:major"]), merged)

        def test_merged_since(self):
            listed = [{"number": 1, "merged_at": "2026-01-02T00:00:00Z", "merge_commit_sha": "a", "labels": ["type:feat"]},
                      {"number": 2, "merged_at": None, "merge_commit_sha": "b", "labels": ["type:breaking"]},
                      {"number": 3, "merged_at": "2026-01-01T00:00:00Z", "merge_commit_sha": "c", "labels": ["type:fix"]}]
            self.assertEqual(merged_since(listed, {"a", "b"}, None), [(1, ["type:feat"])])
            self.assertEqual(merged_since(listed, None, "2026-01-01T12:00:00Z"), [(1, ["type:feat"])])
            self.assertEqual(merged_since(listed, None, None), [(1, ["type:feat"]), (3, ["type:fix"])])

        def test_saved_pulls(self):
            # #585: what the keyed job saves is what the agent's job reads,
            # for the repository and branch it was saved for, and no other.
            import os
            import tempfile
            listed = [{"number": 7, "merged_at": "2026-01-02T00:00:00Z", "merge_commit_sha": "a", "labels": ["type:feat"]}]
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "pulls.json")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(saved("o/r", "main", listed), fh)
                self.assertEqual(load_pulls(path, "o/r", "main"), listed)
                with self.assertRaises(ValueError):
                    load_pulls(path, "o/r", "develop")
                with self.assertRaises(ValueError):
                    load_pulls(path, "o/other", "main")
                os.environ["DX_PULLS"] = path
                try:
                    self.assertEqual(pulls_file(None), path)
                    self.assertEqual(pulls_file("x.json"), "x.json")
                    os.environ["DX_PULLS"] = os.path.join(d, "missing.json")
                    self.assertIsNone(pulls_file(None))
                finally:
                    del os.environ["DX_PULLS"]

        def test_engine_bump(self):
            # #1732: only Bugs and nothing added is a patch; a version:* label wins.
            self.assertEqual(engine_bump(["type:feat"], ["Bug"], False), "patch")
            self.assertEqual(engine_bump(["type:feat"], ["Bug"], True), "minor")
            self.assertEqual(engine_bump(["type:feat"], ["Bug", "Task"], False), "minor")
            self.assertEqual(engine_bump(["type:feat"], None, None), "minor")
            self.assertEqual(engine_bump(["type:fix", "version:minor"], ["Bug"], False), "minor")
            # A change marked breaking is never lowered to a patch.
            self.assertEqual(engine_bump(["type:breaking"], ["Bug"], False), "major")
            self.assertEqual(engine_bump(["type:breaking", "version:patch"], ["Bug"], False), "patch")
            d = decide((1, 0, 0), [(1, ["type:feat"], {"closes": ["Bug"], "adds": False})], 1)
            self.assertEqual(d["next"], "1.0.1")

        def test_monotonic(self):
            # A bigger bump only ever raises the coming version.
            last = (1, 4, 2)
            versions = [decide(last, [(1, ["type:" + t])], 1)["next"] for t in ("docs", "fix", "feat", "breaking")]
            self.assertEqual(versions, ["1.4.3", "1.4.3", "1.5.0", "2.0.0"])
            self.assertEqual(sorted(versions, key=lambda v: tuple(map(int, v.split(".")))), versions)

    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(T))
    sys.exit(0 if result.wasSuccessful() else 1)


def pulls_file(given):
    """The file to read the pull requests from: --pulls-from, else DX_PULLS
    when it names a file that exists, else None (GitHub)."""
    if given:
        return given
    env = os.environ.get("DX_PULLS", "")
    return env if env and os.path.isfile(env) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", help="OWNER/REPO (default: the repository of the current directory)")
    ap.add_argument("--base", default="main")
    ap.add_argument("--tag-prefix", default="", help="what precedes X.Y.Z in the release tags (this repository: v)")
    ap.add_argument("--exclude-tag", default=None, help="a tag to ignore when looking for the last release: the one being released")
    ap.add_argument("--with-pull", type=int, default=None, help="an open pull request whose labels count as if it had merged")
    ap.add_argument("--pulls-from", default=None, help="read the pull requests from this file (--save-pulls wrote it), not GitHub; default: DX_PULLS when that file exists")
    ap.add_argument("--save-pulls", default=None, help="write the base's pull requests, open and closed, into this file and exit")
    ap.add_argument("--json", action="store_true", help="print the answer as JSON")
    ap.add_argument("--test", action="store_true", help="run the self-tests and exit")
    a = ap.parse_args()
    if a.test:
        self_test()
    repo = a.repo or gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()
    if a.save_pulls:
        with open(a.save_pulls, "w", encoding="utf-8") as fh:
            json.dump(saved(repo, a.base, list_pulls(repo, a.base, "all")), fh)
        return
    listed = None
    path = pulls_file(a.pulls_from)
    if path:
        try:
            listed = load_pulls(path, repo, a.base)
        except (OSError, ValueError, KeyError) as e:
            sys.stderr.write("error: %s\n" % e)
            sys.exit(1)
    last, pulls, commits_since = read_github(repo, a.base, a.tag_prefix, a.exclude_tag, listed, is_engine(repo, a.tag_prefix))
    if a.with_pull and a.with_pull not in {p[0] for p in pulls}:
        if listed is not None:
            found = [p["labels"] for p in listed if p["number"] == a.with_pull]
            if not found:
                sys.stderr.write("error: #%d is not among the pull requests in %s\n" % (a.with_pull, path))
                sys.exit(1)
            labels = found[0]
        else:
            labels = json.loads(gh("api", "repos/%s/pulls/%d" % (repo, a.with_pull), "--jq", "[.labels[].name]"))
        pulls = with_pull(pulls, a.with_pull, labels)
    try:
        d = decide(last, pulls, commits_since)
    except ValueError as e:
        sys.stderr.write("error: %s\n" % e)
        sys.exit(1)
    if a.json:
        print(json.dumps(d, indent=2))
        return
    print("last release: %s" % d["last"])
    for b in ("major", "minor", "patch", "none"):
        if d["pulls"].get(b):
            print("  %-6s %s" % (b, ", ".join("#%d" % n for n in d["pulls"][b])))
    if d["pending"]:
        print("pending: a %s release, %s" % (d["bump"], d["next"]))
    else:
        print("pending: nothing to release (the next patch would be %s)" % d["next"])
    print("dev build: %s (%d commits since %s)" % (d["dev"], d["commits_since"], d["last"]))


if __name__ == "__main__":
    main()
