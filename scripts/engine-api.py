#!/usr/bin/env python3
"""The engine's public surface against its last release (#1732).

A caller pins the engine to a version (`uses: DiluxOne/.github/...@vX.Y.Z`)
and trusts that a minor or a patch asks nothing of it. What a caller uses is
read from a tree: each reusable workflow (`on: workflow_call`) with its
inputs (required or not, with a default or not), outputs, secrets (required
or not) and the permissions it asks of the calling job (per scope, the
highest level any of its jobs asks: the job's own `permissions:`, else the
workflow's), and each composite action under .github/actions/*/action.yml
with its inputs and outputs.

The same surface is read at the last release (the highest vX.Y.Z tag, with
`git show`), and each change is either an addition (an optional input or
secret, an output, a workflow or an action) or breaking, with what a caller
would have to do:

  - a workflow or action removed or renamed;
  - an input, output or secret removed;
  - an input that becomes required with no default, or a secret that
    becomes required (or is new and required);
  - a permission scope a workflow asks for that it did not ask for at the
    tag, or at a higher level (v7.9.0, v7.19.0: docs/versioning.md);
  - in policy/installation.yml (what an installation asks of the
    organisation), a new `required` item, one that becomes `required`, or a
    permission of the App asked at a higher access. An `optional` or
    `own-repo` item passes, and so does a release with no such file.

A pull request marked as breaking (a `!` before the `:` of its title, or the
`type:breaking` label) passes: its next version is a major
(next-version.py). One that breaks a caller and is not marked fails.

  engine-api.py check [--root DIR] [--base TAG] [--pr-base REF]
                      [--title T] [--labels L]
                      every change, one per line; exit 1 when one breaks a
                      caller and the pull request is not marked, when no
                      vX.Y.Z tag is found, or when a tree cannot be read.
                      With --pr-base (the pull request's base), only what
                      breaks against it and against the release fails: a
                      breaking change main already holds since the release
                      fails no later pull request. TITLE and LABELS (a JSON list
                      or comma-separated) come from the environment.
  engine-api.py adds [--root DIR] OLD NEW
                      exit 0 when NEW adds to the surface of OLD (two
                      commits), 1 when it does not (next-version.py, C5)
  engine-api.py --test
"""
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORKFLOWS = ".github/workflows"
ACTIONS = ".github/actions"
INSTALLATION = "policy/installation.yml"


def _module(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# `perms`, `reusable`, `on_of` and LEVEL are the callers' contract's, not copied.
contract = _module("caller_contract", "caller-contract.py")
LEVEL = contract.LEVEL


class Disk:
    """The files of a working tree."""

    def __init__(self, root):
        self.root = root

    def list(self, directory):
        path = os.path.join(self.root, directory)
        return sorted(os.listdir(path)) if os.path.isdir(path) else []

    def read(self, rel):
        path = os.path.join(self.root, rel)
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return fh.read()


class Git:
    """The files of a commit or tag, read with git. The commit's whole list
    of paths is read once, so a file it does not hold is None, and a read
    that fails (a ref not fetched, a broken repository) raises instead of
    passing for "nothing there"."""

    def __init__(self, root, ref):
        self.root, self.ref = root, ref
        self._paths = None

    def _git(self, *args):
        out = subprocess.run(["git", "-C", self.root, *args], capture_output=True, text=True)
        if out.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {out.stderr.strip()[:200]}")
        return out.stdout

    def paths(self):
        if self._paths is None:
            self._paths = set(self._git("ls-tree", "-r", "--name-only", "-z", f"{self.ref}^{{commit}}").split("\0")) - {""}
        return self._paths

    def list(self, directory):
        prefix = directory.rstrip("/") + "/"
        return sorted({p[len(prefix):].split("/")[0] for p in self.paths() if p.startswith(prefix)})

    def read(self, rel):
        return self._git("show", f"{self.ref}:{rel}") if rel in self.paths() else None


def _yaml(text):
    import yaml
    try:
        doc = yaml.safe_load(text or "") or {}
    except yaml.YAMLError:
        return {}
    return doc if isinstance(doc, dict) else {}


def _truthy(v):
    return v is True or str(v).lower() == "true"


def _inputs(raw):
    return {str(n): {"required": _truthy((spec or {}).get("required")), "default": "default" in (spec or {})}
            for n, spec in (raw or {}).items()} if isinstance(raw, dict) else {}


def _top(asked, more):
    """The higher level of each scope of two {scope: level}."""
    out = dict(asked)
    for scope, level in (more or {}).items():
        if LEVEL.get(level, 0) > LEVEL.get(out.get(scope, "none"), 0):
            out[scope] = level
    return out


def workflow(doc):
    """The surface of one reusable workflow's document."""
    on = contract.on_of(doc)
    call = (on.get("workflow_call") if isinstance(on, dict) else None) or {}
    asked = {}
    default = contract.perms(doc.get("permissions"))
    for job in (doc.get("jobs") or {}).values():
        if not isinstance(job, dict):
            continue
        own = contract.perms(job.get("permissions")) if "permissions" in job else None
        asked = _top(asked, own if own is not None else default)
    return {"inputs": _inputs(call.get("inputs")), "outputs": sorted(str(o) for o in (call.get("outputs") or {})),
            "secrets": {str(n): {"required": _truthy((spec or {}).get("required"))} for n, spec in (call.get("secrets") or {}).items()},
            "permissions": {s: l for s, l in asked.items() if LEVEL.get(l, 0) > 0}}


def action(doc):
    """The surface of one composite action's document."""
    return {"inputs": _inputs(doc.get("inputs")), "outputs": sorted(str(o) for o in (doc.get("outputs") or {}))}


def installation(text):
    """policy/installation.yml as {(kind, id): {"level", "access"}}, or
    None when there is no such file."""
    if text is None:
        return None
    out = {}
    for item in _yaml(text).get("items") or []:
        if isinstance(item, dict) and item.get("id") and item.get("kind"):
            out[(str(item["kind"]), str(item["id"]))] = {"level": str(item.get("level", "")), "access": item.get("access")}
    return out


def installation_changes(old, new):
    """The changes of policy/installation.yml, as diff's (kind, what, do).
    Nothing to compare when the release had no such file."""
    if old is None or new is None:
        return []
    changes = []
    for key in sorted(new):
        kind, ident = key
        item, before = new[key], old.get(key)
        where = f"the installation's {kind} `{ident}`"
        if item["level"] == "required":
            if before is None:
                changes.append(("breaking", f"{where} is new and required", "the organisation's administrator sets it up before taking this version"
                                if kind != "permission" else f"the organisation's administrator grants its App `{ident}: {item['access']}`"))
                continue
            if before["level"] != "required":
                changes.append(("breaking", f"{where} became required (it was {before['level']})", "the organisation's administrator sets it up before taking this version"))
                continue
            if kind == "permission" and LEVEL.get(str(item["access"]), 0) > LEVEL.get(str(before["access"]), 0):
                changes.append(("breaking", f"{where} is now asked at `{item['access']}` (it was `{before['access']}`)",
                                f"the organisation's administrator grants its App `{ident}: {item['access']}`"))
        elif before is None:
            changes.append(("addition", f"new {item['level']} item of the installation: {kind} `{ident}`", ""))
    return changes


def surface(tree):
    """What a caller uses, from a tree (Disk or Git)."""
    out = {"workflows": {}, "actions": {}, "installation": installation(tree.read(INSTALLATION))}
    for name in tree.list(WORKFLOWS):
        if not name.endswith((".yml", ".yaml")):
            continue
        doc = _yaml(tree.read(f"{WORKFLOWS}/{name}"))
        if doc and contract.reusable(doc):
            out["workflows"][name] = workflow(doc)
    for name in tree.list(ACTIONS):
        for file in ("action.yml", "action.yaml"):
            text = tree.read(f"{ACTIONS}/{name}/{file}")
            if text is not None:
                out["actions"][name] = action(_yaml(text))
                break
    return out


def _needed(spec):
    """An input a caller must pass: required, with no default."""
    return spec["required"] and not spec.get("default")


def _io(kind, name, old, new, changes):
    """The changes of one workflow's or action's inputs and outputs."""
    where = f"{kind} `{name}`"
    for i in sorted(set(old["inputs"]) - set(new["inputs"])):
        changes.append(("breaking", f"{where}: input `{i}` was removed", f"stop passing `{i}` in its `with:`"))
    for i in sorted(new["inputs"]):
        spec = new["inputs"][i]
        before = old["inputs"].get(i)
        if _needed(spec) and (before is None or not _needed(before)):
            what = "is new and required, with no default" if before is None else "became required, with no default"
            changes.append(("breaking", f"{where}: input `{i}` {what}", f"pass `{i}` in its `with:`"))
        elif before is None:
            changes.append(("addition", f"{where}: new optional input `{i}`", ""))
    for o in sorted(set(old["outputs"]) - set(new["outputs"])):
        changes.append(("breaking", f"{where}: output `{o}` was removed", f"stop reading its output `{o}`"))
    for o in sorted(set(new["outputs"]) - set(old["outputs"])):
        changes.append(("addition", f"{where}: new output `{o}`", ""))


def diff(old, new):
    """Each change from `old` to `new` (two surfaces), as (kind, what, do):
    kind "breaking" or "addition", `do` what a caller would have to do."""
    changes = []
    ow, nw = old.get("workflows", {}), new.get("workflows", {})
    for name in sorted(set(ow) - set(nw)):
        changes.append(("breaking", f"workflow `{name}` was removed or renamed", f"stop calling `{name}`, or call it by its new name"))
    for name in sorted(set(nw) - set(ow)):
        changes.append(("addition", f"new workflow `{name}`", ""))
    for name in sorted(set(ow) & set(nw)):
        o, n = ow[name], nw[name]
        _io("workflow", name, o, n, changes)
        for s in sorted(set(o["secrets"]) - set(n["secrets"])):
            changes.append(("breaking", f"workflow `{name}`: secret `{s}` was removed", f"stop passing `{s}` in its `secrets:`"))
        for s in sorted(n["secrets"]):
            before = o["secrets"].get(s)
            if n["secrets"][s]["required"] and (before is None or not before["required"]):
                what = "is new and required" if before is None else "became required"
                changes.append(("breaking", f"workflow `{name}`: secret `{s}` {what}", f"pass `{s}` in its `secrets:` (or `secrets: inherit`)"))
            elif before is None:
                changes.append(("addition", f"workflow `{name}`: new optional secret `{s}`", ""))
        for scope, level in sorted(n["permissions"].items()):
            if LEVEL.get(level, 0) > LEVEL.get(o["permissions"].get(scope, "none"), 0):
                changes.append(("breaking", f"`{name}` now asks for `{scope}: {level}`",
                                "add it to the `permissions:` of the job that calls it"))
    oa, na = old.get("actions", {}), new.get("actions", {})
    for name in sorted(set(oa) - set(na)):
        changes.append(("breaking", f"action `{name}` was removed or renamed", f"stop using `{name}`, or use it by its new name"))
    for name in sorted(set(na) - set(oa)):
        changes.append(("addition", f"new action `{name}`", ""))
    for name in sorted(set(oa) & set(na)):
        _io("action", name, oa[name], na[name], changes)
    changes.extend(installation_changes(old.get("installation"), new.get("installation")))
    return changes


def breaking(changes):
    return [c for c in changes if c[0] == "breaking"]


def labels_of(raw):
    """LABELS as a list: a JSON list, else comma- or newline-separated."""
    raw = (raw or "").strip()
    if not raw:
        return []
    try:
        got = json.loads(raw)
        if isinstance(got, list):
            return [str(x) for x in got]
    except ValueError:
        pass
    return [x.strip() for x in re.split(r"[,\n]", raw) if x.strip()]


def marked(title, labels):
    """A pull request marked as breaking: `!` before the `:` of its title,
    or the `type:breaking` label."""
    return bool(re.match(r"^[A-Za-z]+(\([^)]*\))?!:", title or "")) or "type:breaking" in (labels or [])


def last_release(root):
    """The highest vX.Y.Z tag of the repository at `root`, or None."""
    nv = _module("next_version", "next-version.py")
    out = subprocess.run(["git", "-C", root, "tag", "--list", "v*"], capture_output=True, text=True).stdout.split()
    tags = [(nv.parse(t, "v"), t) for t in out]
    tags = [t for t in tags if t[0]]
    return max(tags)[1] if tags else None


def subject(change):
    """What a change is about (a workflow, an input, a permission scope, an
    item of the installation), whatever it now says of it: the same subject
    against the pull request's base and against the release."""
    what = change[1]
    head = re.split(r" (?:was removed|is new|became required|now asks for|is now asked at)\b", what)[0]
    scope = re.search(r"now asks for `([^:`]+):", what)
    return head + (f" {scope.group(1)}" if scope else "")


def own(changes, since_base):
    """The breaking changes this pull request makes: breaking against its
    base (`since_base`), and still breaking against the release (`changes`).
    One already on main since the release is not this pull request's, and
    neither is one that takes back what main added since the release."""
    released = {subject(c) for c in breaking(changes)}
    return [c for c in breaking(since_base) if subject(c) in released]


def report(changes, base, is_marked, since_base=None, pr_base=None):
    """The lines the check prints, and whether it fails. `changes` are
    against the release `base`; with `since_base` (the changes against the
    pull request's base `pr_base`) only what this pull request breaks fails
    it, and what main already broke since the release is said, not failed."""
    broken = breaking(changes) if since_base is None else own(changes, since_base)
    lines = [f"The engine's surface against {base}, the last release:"]
    if not changes:
        lines.append("  nothing a caller uses changed.")
    for kind, what, do in changes:
        lines.append(f"  - {kind}: {what}" + (f": {do}." if do else "."))
    if since_base is not None:
        before = len(breaking(changes)) - len(broken)
        lines.append(f"This pull request against its base ({pr_base}): {len(broken)} breaking change(s)"
                     + (f"; {before} other(s) were already on main, merged as breaking, so the next version is a major." if before > 0 else "."))
    fails = bool(broken) and not is_marked
    if broken and is_marked:
        lines.append(f"{len(broken)} breaking change(s), and the pull request is marked as breaking: the next version is a major.")
    elif broken:
        lines.append(f"{len(broken)} change(s) break a caller pinned to {base}, and the pull request is not marked as breaking: "
                     "put `!` before the `:` of its title (it then carries `type:breaking`, and the next version is a major), "
                     "or keep what a caller uses. A label or an edit does not run it again (#1740): "
                     "on your own pull request, mark it and push a commit (an empty one will do); "
                     "on the autopilot's, mark it, and the check reads the mark on the autopilot's next push.")
    else:
        lines.append("No change breaks a caller." if since_base is None else "No change of this pull request breaks a caller.")
    return lines, fails


def adds(root, old, new):
    """Whether commit `new` adds to the surface of commit `old`."""
    return any(c[0] == "addition" for c in diff(surface(Git(root, old)), surface(Git(root, new))))


def self_test():
    import unittest

    class T(unittest.TestCase):
        def test_workflow_surface(self):
            doc = _yaml("on:\n  workflow_call:\n    inputs:\n      a: {required: true}\n      b: {required: true, default: x}\n"
                        "    outputs: {o: {value: x}}\n    secrets: {s: {required: true}}\n"
                        "permissions: {contents: read}\njobs:\n  j1: {runs-on: x}\n  j2: {runs-on: x, permissions: {issues: write, contents: none}}\n")
            s = workflow(doc)
            self.assertEqual(s["inputs"], {"a": {"required": True, "default": False}, "b": {"required": True, "default": True}})
            self.assertEqual(s["outputs"], ["o"])
            self.assertEqual(s["secrets"], {"s": {"required": True}})
            self.assertEqual(s["permissions"], {"contents": "read", "issues": "write"})

        def test_permission_added_breaks(self):
            old = {"workflows": {"w.yml": workflow(_yaml("on: workflow_call\njobs:\n  j: {permissions: {issues: write}}\n"))}}
            new = {"workflows": {"w.yml": workflow(_yaml("on: workflow_call\njobs:\n  j: {permissions: {issues: write, pull-requests: read}}\n"))}}
            got = breaking(diff(old, new))
            self.assertEqual(len(got), 1)
            self.assertIn("pull-requests: read", got[0][1])
            self.assertEqual(breaking(diff(new, old)), [], "asking for less breaks no caller")

        def test_additions_do_not_break(self):
            old = {"workflows": {"w.yml": workflow(_yaml("on: workflow_call\njobs: {}\n"))}, "actions": {}}
            new = {"workflows": {"w.yml": workflow(_yaml("on:\n  workflow_call:\n    inputs: {a: {required: false}, b: {required: true, default: 1}}\n"
                                                         "    outputs: {o: {value: 1}}\n    secrets: {s: {required: false}}\njobs: {}\n")),
                                 "n.yml": workflow(_yaml("on: workflow_call\njobs: {}\n"))},
                   "actions": {"a": action({"inputs": {"x": {"required": False}}})}}
            changes = diff(old, new)
            self.assertEqual(breaking(changes), [])
            self.assertEqual(len(changes), 6)

        def test_marked(self):
            self.assertTrue(marked("feat!: drop x", []))
            self.assertTrue(marked("fix(api)!: drop x", []))
            self.assertTrue(marked("feat: x", ["type:breaking"]))
            self.assertFalse(marked("feat: x! now", ["type:feat"]))
            self.assertFalse(marked("", []))

        def test_labels_of(self):
            self.assertEqual(labels_of('["type:breaking", "risk:low"]'), ["type:breaking", "risk:low"])
            self.assertEqual(labels_of("type:feat, risk:low"), ["type:feat", "risk:low"])
            self.assertEqual(labels_of(""), [])

        def test_report(self):
            changes = [("breaking", "workflow `w.yml` was removed or renamed", "stop calling it")]
            self.assertTrue(report(changes, "v1.0.0", False)[1])
            lines, fails = report(changes, "v1.0.0", True)
            self.assertFalse(fails)
            self.assertIn("major", lines[-1])
            self.assertFalse(report([], "v1.0.0", False)[1])

        def test_own_breaking_changes(self):
            tag = {"workflows": {"w.yml": workflow(_yaml("on:\n  workflow_call:\n    inputs: {a: {required: false}}\njobs: {}\n"))}}
            main_ = {"workflows": {"w.yml": workflow(_yaml("on:\n  workflow_call:\n    inputs: {b: {required: false}}\njobs: {}\n"))}}
            self.assertEqual(own(diff(tag, main_), diff(main_, main_)), [], "main's own removal is not this pull request's")
            back = {"workflows": {"w.yml": workflow(_yaml("on: workflow_call\njobs: {}\n"))}}
            self.assertEqual(own(diff(tag, back), diff(main_, back)), [], "taking back what main added since the release breaks no pinned caller")
            req = {"workflows": {"w.yml": workflow(_yaml("on:\n  workflow_call:\n    inputs: {b: {required: true}}\njobs: {}\n"))}}
            self.assertEqual(len(own(diff(tag, req), diff(main_, req))), 1, "required against both, whatever each one says of it")
            lines, fails = report(diff(tag, main_), "v1.0.0", False, diff(main_, main_), "abc")
            self.assertFalse(fails)
            self.assertIn("already on main", "\n".join(lines))

        def test_git_read_fails_loudly(self):
            with self.assertRaises(RuntimeError):
                Git(ROOT, "refs/no/such/ref").read(INSTALLATION)

        def test_installation(self):
            old = installation("items:\n  - {id: A, kind: secret, level: optional}\n  - {id: issues, kind: permission, access: read, level: required}\n")
            self.assertEqual(installation_changes(None, old), [])
            new = installation("items:\n  - {id: A, kind: secret, level: required}\n  - {id: issues, kind: permission, access: write, level: required}\n"
                               "  - {id: B, kind: variable, level: own-repo}\n")
            got = installation_changes(old, new)
            self.assertEqual([c[0] for c in got], ["breaking", "breaking", "addition"])

        def test_this_tree_reads(self):
            s = surface(Disk(ROOT))
            self.assertIn("issue-triage.yml", s["workflows"])
            self.assertNotIn("pull-request.yml", s["workflows"])

    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(T))
    sys.exit(0 if result.wasSuccessful() else 1)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("--root", default=ROOT)
    c.add_argument("--base", default=None, help="the release to compare with (default: the highest vX.Y.Z tag)")
    c.add_argument("--title", default=os.environ.get("TITLE", ""))
    c.add_argument("--labels", default=os.environ.get("LABELS", ""))
    c.add_argument("--pr-base", default=None, help="the pull request's base commit (the workflow: HEAD^1 of the merge commit it checks out); "
                   "only what breaks against it fails the check")
    a2 = sub.add_parser("adds")
    a2.add_argument("--root", default=ROOT)
    a2.add_argument("old")
    a2.add_argument("new")
    a = ap.parse_args(argv)
    if a.test:
        self_test()
    if a.cmd == "adds":
        return 0 if adds(a.root, a.old, a.new) else 1
    if a.cmd != "check":
        ap.print_usage(sys.stderr)
        return 2
    base = a.base or last_release(a.root)
    if not base:
        print("No vX.Y.Z tag in this repository: nothing to compare with. Fetch the tags (checkout with `fetch-depth: 0`).")
        return 1
    try:
        head = surface(Disk(a.root))
        changes = diff(surface(Git(a.root, base)), head)
        since_base = diff(surface(Git(a.root, a.pr_base)), head) if a.pr_base else None
    except RuntimeError as e:
        print(f"Could not read the surface to compare with: {e}")
        return 1
    lines, fails = report(changes, base, marked(a.title, labels_of(a.labels)), since_base, a.pr_base)
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("## Engine API (callers)\n\n" + "\n".join(lines) + "\n")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
