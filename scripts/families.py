#!/usr/bin/env python3
"""The organisation's family list, as the engine reads it (#1367).

`families.yml` lives in one private repository of the organisation,
`.families`. dilux-agentic-workflow owns its one reader, its schema and its
shared examples; this repository carries a copy under scripts/families/,
pinned by version and hash in scripts/families/PIN.yml, and never edits it:
a change goes upstream first, then the copy, the pin and the examples
change together. This script holds only what the reader does not.

  families.py verify [--root DIR]
                     every copied file against its pin (DIR: the copy,
                     scripts/families/ by default): exit 1, naming each
                     file that differs, is missing or is not pinned
  families.py section
                     whether the repository's AGENTS.md (GITHUB_REPOSITORY,
                     read with GH_TOKEN) has a family section: prints
                     `yes`, `no` or `failed`
  families.py gate   whether its work may start (SECTION: yes, no or
                     failed; FAMILIES_TOKEN, read-only on the list's
                     repository; OWNER): prints {"verdict", "why"}, the
                     verdict `start`, `wait` or `again`; never the list
  families.py daily --report FILE
                     the daily check (FAMILIES_TOKEN, read-only on the
                     list's repository; REPOS_TOKEN, metadata of every
                     repository; OWNER): exit 1 when the list's repository
                     is not private, the list cannot be read or is refused,
                     or a repository it lists does not exist. What failed,
                     which names repositories, goes to FILE alone, for the
                     private repository's issue; stdout says only whether
                     it passed
  families.py members --out FILE [--sections-of NAMES [--from NAMES_FILE]] [--at release]
                     the family of GITHUB_REPOSITORY (#1369, trusted runs
                     only; FAMILIES_TOKEN, REPOS_TOKEN read-only, OWNER):
                     each repository's name, visibility and `## Repo
                     family` section, and the family's `tickets`, written
                     to FILE alone, never to the log; exit 1 when any of
                     it could not be read; with --from, the list and each
                     repository's visibility are the ones `names` wrote to
                     NAMES_FILE, and REPOS_TOKEN reads only the AGENTS.md
                     of NAMES (a token scoped to them cannot read a private
                     repository's metadata, review of #1700); with --at
                     release (#1370), each section is the one of the
                     repository's newest published vX.Y.Z release, with its
                     `tag` ("" and no section when it has published none)
  families.py names --out FILE [--unmasked]
                     the same with no section, read with FAMILIES_TOKEN and
                     REPOS_TOKEN (metadata alone): stdout carries only the
                     masks of the family's private repositories (`::add-
                     mask::`, so the rest of the job's log never shows
                     them), FILE the family, FILE.names its repositories by
                     name, comma separated, for a token's `repositories:`;
                     with --unmasked, for a job whose outputs carry data,
                     no mask, and FILE.names only the names its log may
                     show (shown_names)
  families.py --test
"""
import hashlib
import importlib.util
import os
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import http_retry  # noqa: E402

HERE = Path(__file__).resolve().parent
HOME = HERE / "families"
PIN = "PIN.yml"
# Where the list lives: always this repository, private, of the organisation.
LIST_REPO, LIST_FILE = ".families", "families.yml"


# The heading of an AGENTS.md's family section, as dilux-agentic-workflow's
# docs/AGENTS-MD.md defines it.
HEADING = "## Repo family"
API = "https://api.github.com"
# The gate's reasons: public, so they never name a repository of the list.
NO_SECTION = "this repository declares no family: it works on its own rules"
ABSENT = "this repository declares a family and the organisation's family list is not found"
AGAIN = "this repository declares a family and the organisation's family list could not be read: it is asked again on the next sweep"
READ = "this repository declares a family and the organisation's family list is read"


def section(agents_md):
    """Whether AGENTS_MD has the family section: its heading on a line of its
    own, outside a fenced code block. Pure."""
    fenced = False
    for line in (agents_md or "").splitlines():
        if re.match(r"^\s*(```|~~~)", line):
            fenced = not fenced
            continue
        if not fenced and line.strip().lower() == HEADING.lower():
            return True
    return False


def get_file(token, repo, path, opener=None, api=API, ref=""):
    """A file of REPO read through the contents API, at REF (a tag) when
    given, else on its default branch: ("found", text), ("absent", "") on a
    404 of the file or the repository, or ("failed", why) on any other
    error or a timeout. Absent is not a failed read."""
    if not token:
        return "failed", "no token to read it"
    at = f"?ref={urllib.parse.quote(ref, safe='')}" if ref else ""
    req = urllib.request.Request(f"{api}/repos/{repo}/contents/{path}{at}",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw",
                                          "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with http_retry.urlopen(req, timeout=30, opener=opener) as resp:
            return "found", resp.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return "absent", ""
        return "failed", f"HTTP {err.code}"
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError) as err:
        return "failed", type(err).__name__


def fetch(token, owner, opener=None, api=API):
    """The organisation's list, read from OWNER/.families (never a URL taken
    from an input): get_file's three results."""
    return get_file(token, f"{owner}/{LIST_REPO}", LIST_FILE, opener=opener, api=api)


def gate(has_section, result, holder=""):
    """(verdict, why): `start`, `wait` (a section and no list) or `again` (a
    section and a read that failed, or a list the reader refuses: asked again
    on the next sweep). With no section, start, whatever the list. WHY is
    public: it names nothing of the list. Pure."""
    if not has_section:
        return "start", NO_SECTION
    kind, value = result if result else ("failed", "")
    if kind == "absent":
        return "wait", ABSENT
    if kind != "found":
        return "again", AGAIN
    if not read_list(value, holder or f"o/{LIST_REPO}")["ok"]:
        return "again", AGAIN
    return "start", READ


def get_json(token, path, opener=None, api=API):
    """(status, data) of a GET of PATH: 200 and its JSON, or the error's
    status (0 when GitHub could not be reached), with None."""
    if not token:
        return 0, None
    req = urllib.request.Request(f"{api}{path}", headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                                         "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with http_retry.urlopen(req, timeout=30, opener=opener) as resp:
            return 200, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return 0, None


def daily(list_token, repos_token, owner, opener=None, api=API):
    """(ok, lines): the daily check. LINES name what failed, repositories
    among them: they go to the private repository's issue alone."""
    holder = f"{owner}/{LIST_REPO}"
    status, meta = get_json(list_token, f"/repos/{holder}", opener, api)
    if status != 200 or not isinstance(meta, dict):
        return False, [f"{holder} could not be read (status {status}): the App must be installed on it, with read access"]
    if meta.get("private") is not True:
        return False, [f"{holder} is not private: the family list must live in a private repository"]
    kind, text = fetch(list_token, owner, opener=opener, api=api)
    if kind != "found":
        return False, [f"{holder}/{LIST_FILE} could not be read ({kind}{': ' + text if text else ''})"]
    got = read_list(text, holder)
    if not got["ok"]:
        return False, [f"{LIST_FILE} is refused by the reader: {line}" for line in got["refused"]]
    lines = []
    for fam in got["families"]:
        for repo in fam["repos"]:
            status, _ = get_json(repos_token, f"/repos/{repo}", opener, api)
            if status == 404:
                lines.append(f"{repo}, of the family `{fam['name']}`, does not exist (or the App is not installed on it)")
            elif status != 200:
                lines.append(f"{repo}, of the family `{fam['name']}`, could not be checked (status {status})")
    return not lines, lines


def reader():
    """The pinned copy of the reader, as a module (it imports nothing of ours)."""
    spec = importlib.util.spec_from_file_location("dx_families_reader", HOME / "reader.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_list(text, holder):
    """The list read with the copy of the reader: {ok, families, refused,
    family_of}. `refused` holds one line per error, the reader's message with
    what it names (a repository in two families: the repository and both
    families, C3); never printed where the public reads it. `family_of(repo)`
    is the family's name, or "" (compared without case, as the reader does)."""
    data, errors = reader().read(text, holder)
    if errors:
        refused = [f"line {e.get('line')}: {e.get('code')}: {e.get('message', '')}" for e in errors]
        return {"ok": False, "families": [], "refused": refused, "family_of": lambda repo: ""}
    fams = data["families"]
    index = {r.lower(): f["name"] for f in fams for r in f["repos"]}
    return {"ok": True, "families": fams, "refused": [], "family_of": lambda repo: index.get((repo or "").lower(), "")}


def load_pin(text):
    """The pin's files, {path: sha256}, and its upstream and version. Pure:
    the pin is the narrow YAML PIN.yml is written in."""
    import yaml
    data = yaml.safe_load(text) or {}
    files = {str(k): str((v or {}).get("sha256", "")) for k, v in (data.get("files") or {}).items()}
    return {"upstream": data.get("upstream", ""), "version": str(data.get("version", "")), "files": files}


def copied(root):
    """Every file of the copy but the pin, relative to ROOT, sorted."""
    root = Path(root)
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name != PIN
                  and "__pycache__" not in p.parts)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify(root):
    """What differs from the pin, one line each; none when the copy is the
    pinned one."""
    root = Path(root)
    if not (root / PIN).is_file():
        return [f"{PIN} is missing in {root}"]
    pin = load_pin((root / PIN).read_text(encoding="utf-8"))
    if not pin["upstream"] or not pin["version"] or not pin["files"]:
        return [f"{PIN} names no upstream, version or file"]
    out = []
    present = copied(root)
    for path, want in sorted(pin["files"].items()):
        if path not in present:
            out.append(f"{path}: pinned, and missing from the copy")
        elif sha256(root / path) != want:
            out.append(f"{path}: differs from its pinned sha256 ({pin['upstream']} {pin['version']})")
    out += [f"{path}: in the copy, and not pinned" for path in present if path not in pin["files"]]
    return out


# A published release's tag (#1370), as depends.py reads it.
VERSION = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def newest_tag(releases):
    """The newest published vX.Y.Z tag of RELEASES (GitHub's list: drafts
    and pre-releases left out), "" when none. Pure."""
    tags = [str(r.get("tag_name") or "") for r in releases or [] if isinstance(r, dict)
            and not r.get("draft") and not r.get("prerelease") and VERSION.match(str(r.get("tag_name") or ""))]
    return max(tags, key=lambda t: tuple(int(x) for x in VERSION.match(t).groups())) if tags else ""


def released_agents(token, repo, opener=None, api=API):
    """(kind, tag, text): REPO's AGENTS.md at its newest published vX.Y.Z
    release (#1370): ("found", tag, text), ("absent", "", "") when it has
    published none (it is read on `main` alone), ("absent", tag, "") when
    that release has no AGENTS.md, or ("failed", "", why)."""
    status, rels = get_json(token, f"/repos/{repo}/releases?per_page=100", opener, api)
    if status == 404:
        return "absent", "", ""
    if status != 200 or not isinstance(rels, list):
        return "failed", "", f"status {status}"
    tag = newest_tag(rels)
    if not tag:
        return "absent", "", ""
    kind, text = get_file(token, repo, "AGENTS.md", opener=opener, api=api, ref=tag)
    if kind == "failed":
        return "failed", "", text
    return kind, tag, text


def section_text(agents_md):
    """The text of AGENTS_MD's family section, up to the next heading of
    its level or above, outside fenced code; "" when it has none. Pure."""
    out, inside, fenced = [], False, False
    for line in (agents_md or "").splitlines():
        if re.match(r"^\s*(```|~~~)", line):
            fenced = not fenced
        if not fenced and re.match(r"^#{1,2}\s", line):
            if inside:
                break
            inside = line.strip().lower() == HEADING.lower()
            continue
        if inside:
            out.append(line)
    return "\n".join(out).strip()


def members(list_token, repos_token, owner, repo, opener=None, api=API, sections=True):
    """(ok, doc): REPO's family (#1369), for split.py's FAMILY: {members:
    [{repo, id, private, section}], tickets}. Its members [] when REPO is in no
    family. Not ok when the list, a repository's metadata or its AGENTS.md
    could not be read: the split waits, never splits as if there were no
    family. DOC names repositories: it goes to a file, never to a log.
    SECTIONS false (`names`): no AGENTS.md is read, and each section is
    "", for a job that needs the names and visibility alone; a set of
    `owner/name`s, in lower case: only theirs are read (`members
    --sections-of`, the draft job's token, review of #1700)."""
    kind, text = fetch(list_token, owner, opener=opener, api=api)
    if kind != "found":
        return False, {}
    got = read_list(text, f"{owner}/{LIST_REPO}")
    if not got["ok"]:
        return False, {}
    name = got["family_of"](repo)
    fam = next((f for f in got["families"] if f["name"] == name), None) if name else None
    if not fam:
        return True, {"members": [], "tickets": ""}
    out = []
    for r in fam["repos"]:
        status, meta = get_json(repos_token, f"/repos/{r}", opener, api)
        if status != 200 or not isinstance(meta, dict) or not isinstance(meta.get("private"), bool) \
                or not isinstance(meta.get("id"), int) or isinstance(meta.get("id"), bool):
            return False, {}
        agents = ""
        if sections is True or (sections and not isinstance(sections, bool) and r.lower() in sections):
            kind, agents = get_file(repos_token, r, "AGENTS.md", opener=opener, api=api)
            if kind == "failed":
                return False, {}
        # Its numeric id: what split.py's family_sha hashes, never a name
        # (review of #1700).
        out.append({"repo": r, "id": meta["id"], "private": meta["private"], "section": section_text(agents)})
    return True, {"members": out, "tickets": fam.get("tickets") or ""}


def with_sections(doc, repos_token, only, opener=None, api=API, at=""):
    """(ok, doc): DOC (what `names` wrote: the members, their visibility,
    no section) with the `## Repo family` section of each repository in
    ONLY (`owner/name`s, lower case) read with REPOS_TOKEN, the others'
    "". No metadata is read again: a token scoped to ONLY answers 404 for
    a private repository outside it (review of #1700). Not ok when DOC is
    not a family or an AGENTS.md could not be read. AT `release` (#1370):
    each one read at its newest published vX.Y.Z release, with its `tag`."""
    rows = (doc or {}).get("members") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        return False, {}
    out = []
    for m in rows:
        if not isinstance(m, dict) or not m.get("repo") or not isinstance(m.get("private"), bool):
            return False, {}
        agents, tag = "", {}
        if m["repo"].lower() in only:
            if at == "release":
                kind, t, agents = released_agents(repos_token, m["repo"], opener=opener, api=api)
                tag = {"tag": t}
            else:
                kind, agents = get_file(repos_token, m["repo"], "AGENTS.md", opener=opener, api=api)
            if kind == "failed":
                return False, {}
        elif at == "release":
            tag = {"tag": ""}
        out.append({"repo": m["repo"], **({"id": m["id"]} if isinstance(m.get("id"), int) else {}), "private": m["private"], **tag,
                    "section": section_text(agents)})
    return True, {"members": out, "tickets": doc.get("tickets") or ""}


def masks(doc):
    """The workflow commands that hide DOC's private repositories from the
    rest of the job's log (#1369 C4), each by its `owner/name` and its name:
    a step's inputs and environment are printed, and a token scoped to them
    names them in its `repositories:`. Pure."""
    out = []
    for m in (doc or {}).get("members") or []:
        if isinstance(m, dict) and m.get("private") is not False and m.get("repo"):
            for v in (m["repo"], m["repo"].split("/", 1)[-1]):
                line = f"::add-mask::{v}"
                if line not in out:
                    out.append(line)
    return out


def short_names(doc):
    """DOC's repositories by name alone, comma separated, for a token's
    `repositories:`. Pure."""
    return ",".join(m["repo"].split("/", 1)[-1] for m in (doc or {}).get("members") or [] if isinstance(m, dict) and m.get("repo"))


def shown_names(doc, own):
    """DOC's repositories a log of OWN may show, by name alone, comma
    separated (review of #1700): every one when OWN is private (its log is
    private), else the public ones alone. For a job whose outputs carry
    data, which a mask would drop: it masks nothing and names no private
    repository. Pure."""
    rows = [m for m in (doc or {}).get("members") or [] if isinstance(m, dict) and m.get("repo")]
    mine = next((m for m in rows if m["repo"].lower() == str(own or "").lower()), None)
    everyone = bool(mine) and mine.get("private") is True
    return ",".join(m["repo"].split("/", 1)[-1] for m in rows if everyone or m.get("private") is False)


def _test():
    import tempfile
    import shutil
    fails = []

    def check(name, got, want):
        if got != want:
            fails.append(f"{name}: got {got!r}, want {want!r}")

    check("the copy here is the pinned one", verify(HOME), [])
    two = "version: 1\nfamilies:\n  a:\n    repos: [x, y]\n  b:\n    repos: [X]\n"
    got = read_list(two, "o/.families")
    check("C3 a repository in two families is refused", got["ok"], False)
    check("C3 the refusal names it", "o/X" in got["refused"][0] or "o/x" in got["refused"][0], True)
    got = read_list(two.replace("[X]", "[z]"), "o/.families")
    check("a list read", (got["ok"], got["family_of"]("O/Y"), got["family_of"]("o/q")), (True, "a", ""))
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "f"
        shutil.copytree(HOME, dest)
        (dest / "reader.py").write_bytes((dest / "reader.py").read_bytes() + b"#")
        check("one byte more is refused", [l.split(":")[0] for l in verify(dest)], ["reader.py"])
        (dest / "new.txt").write_text("x", encoding="utf-8")
        check("a file not pinned is refused", any(l.startswith("new.txt:") for l in verify(dest)), True)
        (dest / PIN).unlink()
        check("no pin, refused", len(verify(dest)), 1)
    check("section", (section("# A\n## Repo family\n"), section("```\n## Repo family\n```\n"), section("")), (True, False, False))
    check("no section starts", gate(False, ("failed", ""))[0], "start")
    check("absent waits", gate(True, ("absent", "")), ("wait", ABSENT))
    check("failed is asked again", gate(True, ("failed", "HTTP 500"))[0], "again")
    check("a list starts", gate(True, ("found", "version: 1\nfamilies:\n  a:\n    repos: [x]\n"))[0], "start")

    def raising(err):
        def op(req, timeout=30):
            raise err
        return op
    import io
    check("404 is absent", fetch("t", "o", opener=raising(urllib.error.HTTPError("u", 404, "x", {}, io.BytesIO())))[0], "absent")
    check("403 failed", fetch("t", "o", opener=raising(urllib.error.HTTPError("u", 403, "x", {}, io.BytesIO())))[0], "failed")
    check("no token failed", fetch("", "o")[0], "failed")

    def world(private):
        def op(req, timeout=30):
            url = req.full_url
            if url.endswith("/repos/o/.families"):
                return io.BytesIO(json.dumps({"private": private}).encode())
            if url.endswith("/contents/families.yml"):
                return io.BytesIO(b"version: 1\nfamilies:\n  a:\n    repos: [x]\n")
            if url.endswith("/repos/o/x"):
                return io.BytesIO(b"{}")
            raise urllib.error.HTTPError(url, 404, "x", {}, io.BytesIO())
        return op
    check("C5 a private list passes", daily("t", "t", "o", opener=world(True)), (True, []))
    check("#1369 section text", section_text("# A\n## Repo family\nOffers x.\n### Needs\ny\n## Other\nz\n"), "Offers x.\n### Needs\ny")

    def fam_world(fail=""):
        def op(req, timeout=30):
            url = req.full_url
            if fail == "/contents/AGENTS.md" and url.endswith(fail):
                raise urllib.error.HTTPError(url, 500, "x", {}, io.BytesIO())
            if url.endswith("/contents/families.yml"):
                return io.BytesIO(b"version: 1\nfamilies:\n  a:\n    repos: [x, y]\n")
            if url.endswith("/repos/o/x") or url.endswith("/repos/o/y"):
                if fail and url.endswith(fail):
                    raise urllib.error.HTTPError(url, 500, "x", {}, io.BytesIO())
                return io.BytesIO(json.dumps({"id": 2 if url.endswith("/y") else 1, "private": url.endswith("/y")}).encode())
            if url.endswith("/contents/AGENTS.md"):
                return io.BytesIO(b"## Repo family\nOffers dates.\n")
            raise urllib.error.HTTPError(url, 404, "x", {}, io.BytesIO())
        return op
    ok_, doc = members("t", "t", "o", "o/x", opener=fam_world())
    check("#1369 members: the family, private or not, with its sections", (ok_, [(m["repo"], m["private"], m["section"]) for m in doc["members"]]),
          (True, [("o/x", False, "Offers dates."), ("o/y", True, "Offers dates.")]))
    check("#1369 members: in no family, none", members("t", "t", "o", "o/q", opener=fam_world())[1]["members"], [])
    check("#1700 members: each repository's numeric id", [m["id"] for m in doc["members"]], [1, 2])

    def no_id(req, timeout=30):
        if req.full_url.endswith("/repos/o/y"):
            return io.BytesIO(json.dumps({"private": True}).encode())
        return fam_world()(req, timeout)
    check("#1700 members: a metadata with no id is no family", members("t", "t", "o", "o/x", opener=no_id)[0], False)
    ok_, doc = members("t", "t", "o", "o/x", opener=fam_world("/contents/AGENTS.md"), sections=False)
    check("#1369 names: no AGENTS.md read, no section", (ok_, [m["section"] for m in doc["members"]]), (True, ["", ""]))
    check("#1369 names: the private ones masked, by owner/name and name", masks(doc), ["::add-mask::o/y", "::add-mask::y"])
    check("#1369 names: the token's repositories", short_names(doc), "x,y")
    check("#1700 shown: from a public repository, the public ones alone", shown_names(doc, "o/x"), "x")
    check("#1700 shown: from a private one, every one", shown_names(doc, "o/y"), "x,y")
    ok_, doc = members("t", "t", "o", "o/x", opener=fam_world(), sections={"o/x"})
    check("#1700 members: only the sections its token reads", (ok_, [m["section"] for m in doc["members"]]), (True, ["Offers dates.", ""]))
    def scoped(req, timeout=30):
        # A token scoped to o/x alone: o/y (private) answers 404.
        url = req.full_url
        if "/repos/o/y" in url:
            raise urllib.error.HTTPError(url, 404, "x", {}, io.BytesIO())
        return fam_world()(req, timeout)
    base = {"members": [{"repo": "o/x", "private": False, "section": ""}, {"repo": "o/y", "private": True, "section": ""}], "tickets": ""}
    check("#1700 members --from: a token that cannot see the private one still reads the family",
          with_sections(base, "t", {"o/x"}, opener=scoped), (True, {"members": [{"repo": "o/x", "private": False, "section": "Offers dates."},
                                                                               {"repo": "o/y", "private": True, "section": ""}], "tickets": ""}))
    check("#1700 members --from: the ids `names` wrote are kept", [m.get("id") for m in with_sections(
        {"members": [dict(base["members"][0], id=1), dict(base["members"][1], id=2)]}, "t", {"o/x"}, opener=scoped)[1]["members"]], [1, 2])
    check("#1700 members: without --from, the same token fails", members("t", "t", "o", "o/x", opener=scoped, sections={"o/x"})[0], False)
    check("#1700 members --from: a file that is no family fails", with_sections({}, "t", {"o/x"}, opener=scoped)[0], False)
    def released(req, timeout=30):
        url = req.full_url
        if url.endswith("/repos/o/x/releases?per_page=100"):
            return io.BytesIO(json.dumps([{"tag_name": "v1.2.0"}, {"tag_name": "v1.10.0"}, {"tag_name": "v2.0.0", "draft": True},
                                          {"tag_name": "v3.0.0-rc1"}]).encode())
        if url.endswith("/repos/o/x/contents/AGENTS.md?ref=v1.10.0"):
            return io.BytesIO(b"## Repo family\nOffers then.\n")
        if url.endswith("/repos/o/y/releases?per_page=100"):
            return io.BytesIO(b"[]")
        return scoped(req, timeout)
    check("#1370 members --at release: the newest published vX.Y.Z, its tag and section; none, no tag",
          with_sections(base, "t", {"o/x"}, opener=released, at="release")[1]["members"],
          [{"repo": "o/x", "private": False, "tag": "v1.10.0", "section": "Offers then."}, {"repo": "o/y", "private": True, "tag": "", "section": ""}])
    check("#1370 newest tag", newest_tag([{"tag_name": "v0.9.0"}, {"tag_name": "x"}, {"tag_name": "v0.10.1", "prerelease": True}]), "v0.9.0")
    check("#1370 a release list unread fails", with_sections(base, "t", {"o/x"}, opener=raising(urllib.error.HTTPError("u", 500, "x", {}, io.BytesIO())),
                                                              at="release")[0], False)
    check("#1369 members: a metadata unread is no family", members("t", "t", "o", "o/x", opener=fam_world("/repos/o/y"))[0], False)
    check("C5 a public one fails", daily("t", "t", "o", opener=world(False))[0], False)
    for f in fails:
        print("FAIL", f)
    print(f"families.py: {'all checks pass' if not fails else str(len(fails)) + ' failed'}")
    return 1 if fails else 0


def _flag(argv, name):
    return argv[argv.index(name) + 1] if name in argv[:-1] else ""


def main(argv):
    if argv[:1] == ["--test"]:
        return _test()
    if argv[:1] == ["section"]:
        kind, text = get_file(os.environ.get("GH_TOKEN", ""), os.environ.get("GITHUB_REPOSITORY", ""), "AGENTS.md")
        print("failed" if kind == "failed" else "yes" if kind == "found" and section(text) else "no")
        return 0
    if argv[:1] == ["gate"]:
        has = os.environ.get("SECTION", "")
        owner = os.environ.get("OWNER", "")
        if has == "failed":
            verdict, why = "again", AGAIN
        elif has != "yes":
            verdict, why = gate(False, None)
        else:
            verdict, why = gate(True, fetch(os.environ.get("FAMILIES_TOKEN", ""), owner), f"{owner}/{LIST_REPO}")
        print(json.dumps({"verdict": verdict, "why": why}))
        return 0
    if argv[:1] == ["daily"]:
        report = argv[argv.index("--report") + 1] if "--report" in argv[:-1] else ""
        ok, lines = daily(os.environ.get("FAMILIES_TOKEN", ""), os.environ.get("REPOS_TOKEN", ""), os.environ.get("OWNER", ""))
        if report:
            with open(report, "w", encoding="utf-8") as fh:
                fh.write("The family list passes its daily check.\n" if ok else
                         "The family list fails its daily check:\n\n" + "".join(f"- {line}\n" for line in lines))
        print("The family check passed." if ok else "The family check failed, see the private repository.")
        return 0 if ok else 1
    if argv[:1] == ["names"]:
        # #1369: the parts job's and the sweep's read, before a token is
        # scoped to the family: the private names are masked first.
        out = argv[argv.index("--out") + 1] if "--out" in argv[:-1] else ""
        if not out:
            print("names needs --out FILE", file=sys.stderr)
            return 64
        ok, doc = members(os.environ.get("FAMILIES_TOKEN", ""), os.environ.get("REPOS_TOKEN", ""), os.environ.get("OWNER", ""),
                          os.environ.get("GITHUB_REPOSITORY", ""), sections=False)
        # --unmasked (review of #1700): a job whose outputs carry data,
        # which GitHub drops when they hold a masked value. Nothing is
        # masked, and FILE.names holds only the names its log may show.
        unmasked = "--unmasked" in argv
        if ok:
            for line in [] if unmasked else masks(doc):
                print(line)
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            with open(out + ".names", "w", encoding="utf-8") as fh:
                fh.write(shown_names(doc, os.environ.get("GITHUB_REPOSITORY", "")) if unmasked else short_names(doc))
        print("The family is read." if ok else "The family could not be read: it is asked again on the next start.")
        return 0 if ok else 1
    if argv[:1] == ["members"]:
        # #1369: trusted runs only. The family names repositories, private
        # ones among them: it goes to --out, never to the log.
        out = argv[argv.index("--out") + 1] if "--out" in argv[:-1] else ""
        if not out:
            print("members needs --out FILE", file=sys.stderr)
            return 64
        owner = os.environ.get("OWNER", "")
        only = True
        if "--sections-of" in argv[:-1]:
            # Only the AGENTS.md of these (names alone, comma separated),
            # the repositories the job's token reads (review of #1700).
            only = {f"{owner}/{n.strip()}".lower() for n in argv[argv.index("--sections-of") + 1].split(",") if n.strip()}
        if _flag(argv, "--at") not in ("", "release"):
            print("members --at takes `release` alone", file=sys.stderr)
            return 64
        if _flag(argv, "--at") == "release" and ("--from" not in argv[:-1] or only is True):
            print("members --at release needs --sections-of and --from", file=sys.stderr)
            return 64
        if "--from" in argv[:-1] and only is not True:
            # The visibility `names` read with the metadata token: this
            # job's token reads the AGENTS.md of ONLY alone.
            try:
                with open(argv[argv.index("--from") + 1], encoding="utf-8") as fh:
                    base = json.load(fh)
            except (OSError, ValueError):
                base = None
            ok, doc = with_sections(base, os.environ.get("REPOS_TOKEN", ""), only,
                                    at="release" if _flag(argv, "--at") == "release" else "")
        else:
            ok, doc = members(os.environ.get("FAMILIES_TOKEN", ""), os.environ.get("REPOS_TOKEN", ""), owner,
                              os.environ.get("GITHUB_REPOSITORY", ""), sections=only)
        if ok:
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
        print("The family is read." if ok else "The family could not be read: it is asked again on the next start.")
        return 0 if ok else 1
    if argv[:1] == ["verify"]:
        root = HOME
        if argv[1:2] == ["--root"] and len(argv) > 2:
            root = Path(argv[2])
        bad = verify(root)
        for line in bad:
            print(f"::error::The family reader's copy: {line}")
        if bad:
            print("The copy changes only with upstream: copy it again with its pin (scripts/families/PIN.yml).")
            return 1
        print("The family reader's copy is the pinned one.")
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
