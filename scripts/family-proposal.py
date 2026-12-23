#!/usr/bin/env python3
"""The engine proposes the families of repositories (#1368).

Writing `families.yml` by hand means reading every repository to know what
each one does and which others it needs. This script reads them for
evidence, with no model: a plugin header that requires another
(`Requires Plugins:`), a manifest's requirement of another repository's
package (composer.json, package.json), a hook one repository defines
(`do_action`, `apply_filters`) and another uses (`add_action`,
`add_filter`), a REST namespace one registers and another calls. Each link is
an edge with its evidence (file, line, text); the families are the connected
parts of that graph. A likeness of names is a hint, shown as one, and never
puts a repository in a family.

A maintainer decides: the proposal is one issue in the private repository of
the list, with its table; nothing is written to `families.yml` before they
accept it (docs/families.md).

  family-proposal.py --test
"""
import json
import re
import sys

# What is read of one file, and how much of it the evidence quotes.
QUOTE = 160
# A family's name: the reader's shape (scripts/families/reader.py, FAMILY).
FAMILY = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")

HEADER = re.compile(r"^[\s/*#@]*([A-Za-z][A-Za-z ]*?):\s*(.*?)\s*(?:\*/)?\s*$")
HOOK_DEF = re.compile(r"\b(?:do_action|do_action_ref_array|apply_filters|apply_filters_ref_array)\s*\(\s*['\"]([A-Za-z0-9_./-]+)['\"]")
HOOK_USE = re.compile(r"\b(?:add_action|add_filter|has_action|has_filter|remove_action|remove_filter)\s*\(\s*['\"]([A-Za-z0-9_./-]+)['\"]")
REST_DEF = re.compile(r"\bregister_rest_route\s*\(\s*['\"]([A-Za-z0-9_.-]+/v\d+)['\"]")
REST_USE = re.compile(r"(?:wp-json/|rest_url\s*\(\s*['\"]/?)([A-Za-z0-9_.-]+/v\d+)")


def _ev(path, line_no, line):
    return {"file": path, "line": line_no, "text": line.strip()[:QUOTE]}


def _say(ev):
    return f"{ev['file']}:{ev['line']}: {ev['text']}"


def _json_text(text):
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _line_of(text, needle):
    for no, line in enumerate(text.splitlines(), 1):
        if needle in line:
            return no, line
    return 1, needle


def facts(files, description=""):
    """What one repository's FILES ({path: text}) say about it, with no
    model: its plugin slugs and packages, what it requires, the hooks and
    REST namespaces it defines and uses, and what it does (the plugin
    header's Description, else a manifest's, else DESCRIPTION, the
    repository's own). JSON, kept in the proposal's state so an unchanged
    repository is not read again. Pure."""
    out = {"slugs": [], "packages": [], "requires": [], "needs": [], "what": "",
           "hooks_def": {}, "hooks_use": {}, "rest_def": {}, "rest_use": {}}
    whats = []
    for path in sorted(files):
        text = files[path] or ""
        name = path.rsplit("/", 1)[-1]
        if path.endswith(".php") and "/" not in path:
            header = {}
            for no, line in enumerate(text.splitlines()[:60], 1):
                m = HEADER.match(line)
                if m and m.group(1).strip().lower() not in header:
                    header[m.group(1).strip().lower()] = (no, line, m.group(2))
            if "plugin name" in header:
                out["slugs"].append(name[:-4].lower())
                if header.get("description", (0, "", ""))[2]:
                    whats.append(header["description"][2])
                if "requires plugins" in header:
                    no, line, value = header["requires plugins"]
                    for slug in [s.strip().lower() for s in value.split(",") if s.strip()]:
                        out["requires"].append({"slug": slug, **_ev(path, no, line)})
        if name in ("composer.json", "package.json") and "/" not in path:
            data = _json_text(text)
            if data is None:
                continue
            if isinstance(data.get("name"), str) and data["name"]:
                out["packages"].append(data["name"].lower())
            if isinstance(data.get("description"), str) and data["description"]:
                whats.append(data["description"])
            keys = ("require", "require-dev") if name == "composer.json" else ("dependencies", "devDependencies", "peerDependencies")
            for key in keys:
                deps = data.get(key)
                if isinstance(deps, dict):
                    for pkg in sorted(deps):
                        no, line = _line_of(text, f'"{pkg}"')
                        out["needs"].append({"package": pkg.lower(), **_ev(path, no, line)})
        if path.endswith((".php", ".js", ".ts", ".jsx", ".tsx")):
            for no, line in enumerate(text.splitlines(), 1):
                for pattern, key in ((HOOK_DEF, "hooks_def"), (HOOK_USE, "hooks_use"), (REST_DEF, "rest_def"), (REST_USE, "rest_use")):
                    for m in pattern.finditer(line):
                        out[key].setdefault(m.group(1), _ev(path, no, line))
    out["what"] = (whats[0] if whats else description or "").strip()[:QUOTE]
    return out


def edges(facts_by_repo):
    """Every link of evidence between two repositories: [{from, to, kind,
    evidence}], FROM being the one that needs TO, sorted; one per pair and
    kind. A hook or a namespace links only when one repository alone defines
    it. Pure."""
    names = sorted(facts_by_repo)
    by_slug, by_pkg = {}, {}
    for repo in names:
        f = facts_by_repo[repo]
        for slug in [repo.lower()] + f.get("slugs", []):
            by_slug.setdefault(slug, repo)
        for pkg in f.get("packages", []):
            by_pkg.setdefault(pkg, repo)
    found = {}

    def add(src, dst, kind, ev):
        if dst and dst != src:
            found.setdefault((src, dst, kind), ev)

    for kind, def_key, use_key in (("hook", "hooks_def", "hooks_use"), ("rest", "rest_def", "rest_use")):
        owners = {}
        for repo in names:
            for key in facts_by_repo[repo].get(def_key, {}):
                owners.setdefault(key, set()).add(repo)
        for repo in names:
            for key, ev in sorted(facts_by_repo[repo].get(use_key, {}).items()):
                if len(owners.get(key, ())) == 1:
                    add(repo, next(iter(owners[key])), kind, ev)
    for repo in names:
        f = facts_by_repo[repo]
        for req in f.get("requires", []):
            add(repo, by_slug.get(req["slug"]), "requires", req)
        for need in f.get("needs", []):
            add(repo, by_pkg.get(need["package"]), "package", need)
    order = {"requires": 0, "package": 1, "hook": 2, "rest": 3}
    return [{"from": s, "to": d, "kind": k, "evidence": _say(found[(s, d, k)])}
            for s, d, k in sorted(found, key=lambda t: (t[0], t[1], order[t[2]]))]


def family_name(repos):
    """A family's name from its repositories: the first one's, in the
    reader's shape. Pure."""
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", sorted(repos)[0]).strip("-_") or "family"
    return name if FAMILY.match(name) else f"f-{name}"


def families_of(names, links):
    """The connected parts of the evidence graph of two repositories or
    more: [{name, repos}], sorted. Pure."""
    parent = {n: n for n in names}

    def root(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n
    for e in links:
        if e["from"] in parent and e["to"] in parent:
            parent[root(e["from"])] = root(e["to"])
    groups = {}
    for n in names:
        groups.setdefault(root(n), []).append(n)
    fams = [sorted(g) for g in groups.values() if len(g) > 1]
    return sorted(({"name": family_name(g), "repos": g} for g in fams), key=lambda f: f["name"])


def stem(repo, owner=""):
    """A repository's stem: its name's first part after the organisation's
    prefix (`dilux-shop-api` of DiluxOne: `shop`), or "" when too short to
    say anything. Pure."""
    parts = [p for p in re.split(r"[-_.]+", (repo or "").lower()) if p]
    own = (owner or "").lower()
    if len(parts) > 1 and own and len(parts[0]) >= 3 and own.startswith(parts[0]):
        parts = parts[1:]
    return parts[0] if parts and len(parts[0]) >= 3 else ""


def hints(names, family, owner=""):
    """Repositories whose names look alike (the same stem) and that the
    evidence did not put in one family: [{stem, repos}]. A hint is shown as
    one and never makes an edge (#1368 C2). Pure."""
    by_stem = {}
    for repo in sorted(names):
        s = stem(repo, owner)
        if s:
            by_stem.setdefault(s, []).append(repo)
    out = []
    for s, repos in sorted(by_stem.items()):
        if len(repos) > 1 and len({family.get(r, "") or f"-{r}" for r in repos}) > 1:
            out.append({"stem": s, "repos": repos})
    return out


def table(facts_by_repo, links, edits=None, owner=""):
    """The proposal's table: {rows: [{repo, family, what, evidence}],
    hints: [{stem, repos}]}, one row per repository, sorted. EDITS ({repo:
    family or None}) are the maintainer's corrections, applied over what the
    evidence says. Pure."""
    names = sorted(facts_by_repo)
    family = {r: f["name"] for f in families_of(names, links) for r in f["repos"]}
    for repo, fam in (edits or {}).items():
        if repo in facts_by_repo:
            family[repo] = fam or ""
    rows = []
    for repo in names:
        ev = [f"{e['kind']}: {e['evidence']}" for e in links if e["from"] == repo]
        ev += [f"{e['kind']} by {e['from']}: {e['evidence']}" for e in links if e["to"] == repo]
        rows.append({"repo": repo, "family": family.get(repo, ""), "what": facts_by_repo[repo].get("what", ""), "evidence": ev})
    return {"rows": rows, "hints": hints(names, family, owner)}


def parse_edits(text, names):
    """The model's answer, read with no trust: ({repo: family or None},
    refused). Only a JSON list of {"repo", "family"} (or {"edits": [...]})
    is read; a repository not in NAMES, a family not in the reader's shape
    or anything else is refused, one line each. Pure."""
    canon = {n.lower(): n for n in names}
    body = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", body, re.S)
    if fenced:
        body = fenced.group(1).strip()
    try:
        data = json.loads(body)
    except ValueError:
        return {}, ["the answer is not the JSON list of edits"]
    if isinstance(data, dict):
        data = data.get("edits")
    if not isinstance(data, list):
        return {}, ["the answer is not the JSON list of edits"]
    edits, refused = {}, []
    for item in data:
        if not isinstance(item, dict) or set(item) - {"repo", "family"} or "repo" not in item:
            refused.append(f"not an edit: {json.dumps(item)[:QUOTE]}")
            continue
        repo, fam = canon.get(str(item["repo"]).lower()), item.get("family")
        if repo is None:
            refused.append(f"{str(item['repo'])[:QUOTE]} is not in the table")
        elif fam is not None and not (isinstance(fam, str) and FAMILY.match(fam)):
            refused.append(f"{repo}: the family {json.dumps(fam)[:QUOTE]} is not a family's name")
        else:
            edits[repo] = fam
    return edits, refused


def apply_edits(current, new):
    """The maintainer's corrections so far, with NEW over them: {repo:
    family or None}. Pure."""
    out = dict(current or {})
    out.update(new or {})
    return out


def _cell(text):
    return (text or "").replace("|", "\\|").replace("\n", " ")


def render(tab):
    """The table, in Markdown, for the private issue. Pure."""
    lines = ["| Family | Repository | What it does | Evidence |", "| --- | --- | --- | --- |"]
    for r in sorted(tab["rows"], key=lambda r: (r["family"] == "", r["family"], r["repo"])):
        ev = "<br>".join(_cell(e) for e in r["evidence"]) or "none"
        lines.append(f"| {_cell(r['family']) or '(on its own)'} | {_cell(r['repo'])} | {_cell(r['what'])} | {ev} |")
    if tab.get("hints"):
        lines += ["", "Hints: names that look alike. A hint is not evidence and puts no repository in a family.", ""]
        lines += [f"- hint `{_cell(h['stem'])}`: {', '.join(_cell(r) for r in h['repos'])}" for h in tab["hints"]]
    return "\n".join(lines) + "\n"


def _test():
    fails = []

    def check(name, got, want):
        if got != want:
            fails.append(f"{name}: got {got!r}, want {want!r}")

    core = facts({"core.php": "<?php\n/*\n * Plugin Name: Core\n * Description: The core\n */\ndo_action('core_ready');\n"})
    addon = facts({"addon.php": "<?php\n/*\n * Plugin Name: Addon\n * Requires Plugins: core\n */\nadd_action('core_ready', 'f');\n"})
    check("a header is read", (core["slugs"], core["what"], addon["requires"][0]["slug"]), (["core"], "The core", "core"))
    links = edges({"core": core, "addon": addon, "other": facts({})})
    check("C1 a header links", [(e["from"], e["to"], e["kind"]) for e in links], [("addon", "core", "requires"), ("addon", "core", "hook")])
    check("C1 one family", families_of(["addon", "core", "other"], links), [{"name": "addon", "repos": ["addon", "core"]}])
    pkg = facts({"composer.json": '{"name": "o/lib", "description": "A lib"}'})
    use = facts({"composer.json": '{"require": {"o/lib": "^1"}}'})
    check("a package links", [e["kind"] for e in edges({"lib": pkg, "app": use})], ["package"])
    check("a family name is the reader's shape", family_name(["9x", "y"]), "f-9x")
    check("C2 a stem after the prefix", (stem("dilux-shop-api", "DiluxOne"), stem("shop-web"), stem("ab")), ("shop", "shop", ""))
    alike = table({"dilux-shop-api": facts({}), "dilux-shop-web": facts({})}, [], owner="DiluxOne")
    check("C2 alike names: no family", [r["family"] for r in alike["rows"]], ["", ""])
    check("C2 alike names: a hint", alike["hints"], [{"stem": "shop", "repos": ["dilux-shop-api", "dilux-shop-web"]}])
    check("C2 no hint inside one family", hints(["shop-a", "shop-b"], {"shop-a": "f", "shop-b": "f"}), [])
    three = {"core": core, "addon": addon, "lone": facts({"lone.php": "<?php\n/*\n * Plugin Name: Lone\n * Requires Plugins: core\n */\n"})}
    links3 = edges(three)
    edits, refused = parse_edits('```json\n[{"repo": "Lone", "family": null}, {"repo": "x", "family": "y"}, {"repo": "core", "family": "1bad"}]\n```', sorted(three))
    check("C3 the edits are checked", (edits, len(refused)), ({"lone": None}, 2))
    before, after = table(three, links3), table(three, links3, apply_edits({}, edits))
    check("C3 on its own", [r["family"] for r in after["rows"] if r["repo"] == "lone"], [""])
    check("C3 the rest does not change", [r for r in after["rows"] if r["repo"] != "lone"], [r for r in before["rows"] if r["repo"] != "lone"])
    check("C3 words are no edit", parse_edits("put all in one", ["a"])[0], {})
    for f in fails:
        print("FAIL", f)
    print(f"family-proposal.py: {'all checks pass' if not fails else str(len(fails)) + ' failed'}")
    return 1 if fails else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return _test()
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
