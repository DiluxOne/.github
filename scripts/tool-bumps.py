#!/usr/bin/env python3
"""The bump of a tool a check downloads (#1068 C2): a new release reaches
tools/versions.yml through one pull request that changes that file alone.

.github/workflows/tool-bumps.yml runs it daily, on this repository's main,
never on a fork's code:

  tool-bumps.py plan            for each tool of tools/versions.yml that
                                names its `releases`, the latest release
                                on GitHub; one newer than the file's is
                                downloaded from the file's `url` and its
                                SHA-512 computed: JSON [{tool, from, to,
                                sha512, url}], [] when every tool is current
  tool-bumps.py open --plan F   for each bump of the plan with no pull
                                request open for it: the branch
                                `build/bump-<tool>-<version>` from main, one
                                commit (the contents API, so GitHub signs
                                it) that changes the tool's `version` and
                                `sha512` in tools/versions.yml and nothing
                                else, and the pull request `build(deps):
                                bump <tool> to <version>`, opened by
                                dilux-bot so every check runs on it; a
                                person merges it (tools/** is high risk)
  tool-bumps.py --test          self-test

Environment: GH_TOKEN (dilux-bot's: contents and pull-requests write, for
`open`; read for `plan`), GITHUB_REPOSITORY (owner/name). The checksum is
computed at the time of the pull request from the download its `url`
gives, which is what makes the download safe: a file replaced upstream
later does not match it, and scripts/tool.sh refuses it.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import http_retry  # noqa: E402  GitHub's 5xx, retried (#1437)

VERSIONS = os.path.join(HERE, "..", "tools", "versions.yml")
PATH = "tools/versions.yml"
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
SHA512_RE = re.compile(r"^[0-9a-f]{128}$")
AI_LINE = "🤖 AI-generated · Claude Opus 5.6 (Anthropic)"


def parse(text):
    """{tool: {key: value}} of a tools/versions.yml text: one entry per tool,
    `key: value` one line each, as scripts/tool.sh reads it. Pure."""
    out, tool = {}, None
    for line in (text or "").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            tool = line.split(":", 1)[0].strip()
            out[tool] = {}
        elif tool is not None and ":" in line:
            key, value = line.strip().split(":", 1)
            out[tool][key.strip()] = value.split(" #", 1)[0].strip()
    return out


def newer(candidate, current):
    """Whether version `candidate` is newer than `current` (both X.Y.Z). Pure."""
    if not VERSION_RE.match(candidate or "") or not VERSION_RE.match(current or ""):
        return False
    return tuple(map(int, candidate.split("."))) > tuple(map(int, current.split(".")))


def bump(text, tool, version, sha512):
    """The text with `tool`'s `version` and `sha512` lines replaced, and
    nothing else. Raises ValueError on a version or checksum that is not
    one, or a tool the text does not have. Pure."""
    if not VERSION_RE.match(version) or not SHA512_RE.match(sha512):
        raise ValueError(f"not a version and a SHA-512: {version!r} {sha512!r}")
    lines, inside, done = text.split("\n"), False, set()
    for i, line in enumerate(lines):
        if line and not line.startswith((" ", "#")):
            inside = line.split(":", 1)[0].strip() == tool
            continue
        m = re.match(r"^(\s+)(version|sha512):(\s*)\S+(.*)$", line)
        if inside and m:
            value = version if m.group(2) == "version" else sha512
            lines[i] = f"{m.group(1)}{m.group(2)}:{m.group(3) or ' '}{value}{m.group(4)}"
            done.add(m.group(2))
    if done != {"version", "sha512"}:
        raise ValueError(f"{tool} has no version and sha512 lines")
    return "\n".join(lines)


def plan(text, latest, fetch):
    """The bumps due (`latest(releases)`: the latest release's version, or
    None; `fetch(url)`: its bytes). Pure but for the two."""
    out = []
    for tool, entry in parse(text).items():
        if not entry.get("releases"):
            continue
        new = latest(entry["releases"])
        if not new or not newer(new, entry.get("version", "")):
            continue
        url = entry.get("url", "").replace("{version}", new)
        if not url.startswith("https://"):
            raise ValueError(f"{tool}: its url is not https ({url[:80]})")
        out.append({"tool": tool, "from": entry.get("version", ""), "to": new, "url": url,
                    "sha512": hashlib.sha512(fetch(url)).hexdigest()})
    return out


def branch_of(item):
    return f"build/bump-{item['tool']}-{item['to']}"


def title_of(item):
    return f"build(deps): bump {item['tool']} to {item['to']}"


def body_of(item):
    return (f"## 📝 What changes\n\n`{item['tool']}` from {item['from']} to {item['to']} in `{PATH}`, with the SHA-512 of "
            f"{item['url']} computed when this pull request was opened. Nothing else changes: the shared workflows and every "
            "kind's `make pre-pr` install the tool from that file (`scripts/tool.sh`).\n\n"
            "Behaviour: none, a newer release of a tool the checks run\n\n"
            f"## 💡 Why\n\nA new release of {item['tool']} enters only through a pull request that bumps it and runs every check "
            "(DiluxOne/.github#1068). A person merges it, and the next release of the engine carries it to every repository.\n\n"
            f"{AI_LINE}")


def gh(*args, input_text=None):
    out = subprocess.run(["gh", *args], capture_output=True, text=True, input=input_text)
    if out.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {out.stderr.strip()[:300]}")
    return out.stdout


def _engine_post():
    import importlib.util
    spec = importlib.util.spec_from_file_location("engine_post_tb", os.path.join(HERE, "engine-post.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def open_bumps(repo, items, run=gh):
    """For each bump with no pull request open for its branch, its branch,
    its one commit to tools/versions.yml and its pull request. A branch
    left by a bump whose pull request closed, or whose run stopped half
    way, is reset to main (no pull request is open for it). One bump that
    fails is a warning; the others still open. Prints what it did; returns
    the pull requests' links."""
    opened = []
    main = json.loads(run("api", f"repos/{repo}/git/ref/heads/main"))["object"]["sha"]
    for item in items:
        try:
            url = open_bump(repo, item, main, run)
        except RuntimeError as err:
            print(f"::warning::{branch_of(item)}: the bump could not be opened: {str(err)[:300]}")
            continue
        if url:
            opened.append(url)
    return opened


def open_bump(repo, item, main, run=gh):
    """One bump: its pull request's link, or None when one is open."""
    branch = branch_of(item)
    if json.loads(run("api", f"repos/{repo}/pulls?state=open&head={repo.split('/')[0]}:{branch}") or "[]"):
        print(f"{branch}: its pull request is open already")
        return None
    # Held to what a person's pull request is (#694): its title and branch.
    _engine_post().refuse("pull", title_of(item), branch, body_of(item))
    current = json.loads(run("api", f"repos/{repo}/contents/{PATH}?ref={main}"))
    text = base64.b64decode(current["content"]).decode("utf-8")
    new = bump(text, item["tool"], item["to"], item["sha512"])
    try:
        run("api", "-X", "POST", f"repos/{repo}/git/refs", "-f", f"ref=refs/heads/{branch}", "-f", f"sha={main}")
    except RuntimeError as err:
        if "already exists" not in str(err):
            raise
        run("api", "-X", "PATCH", f"repos/{repo}/git/refs/heads/{branch}", "-f", f"sha={main}", "-F", "force=true")
    run("api", "-X", "PUT", f"repos/{repo}/contents/{PATH}", "--input", "-", input_text=json.dumps({
        "message": title_of(item), "branch": branch, "sha": current["sha"],
        "content": base64.b64encode(new.encode("utf-8")).decode("ascii")}))
    url = run("pr", "create", "--repo", repo, "--base", "main", "--head", branch, "--title", title_of(item), "--body", body_of(item)).strip()
    print(f"{branch}: {url}")
    return url


def latest_release(releases):
    """The latest release of GitHub repository `releases` (owner/name), its
    tag without a leading v, or None when it is not X.Y.Z."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", releases):
        return None
    tag = gh("api", f"repos/{releases}/releases/latest", "--jq", ".tag_name").strip()
    tag = tag[1:] if tag.startswith("v") else tag
    return tag if VERSION_RE.match(tag) else None


def fetch(url):
    with http_retry.urlopen(url, timeout=120) as response:  # noqa: S310  https only, checked in plan()
        return response.read()


def self_test():
    fails = []

    def check(name, got, want):
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        if got != want:
            fails.append(name)

    text = ("# header\nwp-cli:\n  version: 2.12.0\n  url: https://example.com/v{version}/wp-{version}.phar\n"
            f"  sha512: {'a' * 128}\n  releases: wp-cli/wp-cli\nother:\n  version: 1.0.0\n  url: https://x/{{version}}\n  sha512: {'b' * 128}\n")
    check("parse reads each tool's keys", (parse(text)["wp-cli"]["version"], parse(text)["other"].get("releases")), ("2.12.0", None))
    check("newer compares numbers, not text", (newer("2.13.0", "2.12.0"), newer("2.9.0", "2.12.0"), newer("2.12.0", "2.12.0"), newer("v3", "2.12.0")),
          (True, False, False, False))
    new = bump(text, "wp-cli", "3.0.1", "c" * 128)
    changed = [(a, b) for a, b in zip(text.split("\n"), new.split("\n")) if a != b]
    check("C2: a bump changes the tool's version and sha512 lines, and nothing else",
          changed, [("  version: 2.12.0", "  version: 3.0.1"), (f"  sha512: {'a' * 128}", f"  sha512: {'c' * 128}")])
    for bad in (("wp-cli", "3.0", "c" * 128), ("wp-cli", "3.0.1", "zz"), ("nope", "3.0.1", "c" * 128)):
        try:
            bump(text, *bad)
            check(f"a bump refuses {bad[:2]}", "accepted", "refused")
        except ValueError:
            check(f"a bump refuses {bad[:2]}", "refused", "refused")
    got = plan(text, lambda r: "3.0.1" if r == "wp-cli/wp-cli" else None, lambda url: b"phar")
    check("C2: the plan bumps a tool whose latest release is newer, with its download's checksum",
          got, [{"tool": "wp-cli", "from": "2.12.0", "to": "3.0.1", "url": "https://example.com/v3.0.1/wp-3.0.1.phar",
                 "sha512": hashlib.sha512(b"phar").hexdigest()}])
    check("and none when it is current, or the release is no version", (plan(text, lambda r: "2.12.0", None), plan(text, lambda r: None, None)), ([], []))
    calls = []

    def stub(*args, input_text=None):
        calls.append((args, input_text))
        if args[1].endswith("git/ref/heads/main"):
            return json.dumps({"object": {"sha": "m" * 40}})
        if "pulls?state=open" in args[1]:
            return "[]" if "3.0.1" in args[1] else '[{"number": 1}]'
        if "/contents/" in args[1] and args[0] == "api" and len(args) == 2:
            return json.dumps({"sha": "blob", "content": base64.b64encode(text.encode()).decode()})
        if args[0] == "pr":
            return "https://github.com/o/r/pull/9\n"
        return "{}"
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        opened = open_bumps("o/r", got + [dict(got[0], to="3.0.0")], run=stub)
    put = [json.loads(i) for a, i in calls if a[:3] == ("api", "-X", "PUT")]
    check("C2: one pull request, for the bump not open yet", opened, ["https://github.com/o/r/pull/9"])
    check("C2: its one commit writes tools/versions.yml, the bumped text, on its branch",
          [(c[0][3], p["branch"], base64.b64decode(p["content"]).decode()) for c, p in zip([c for c in calls if c[0][:3] == ("api", "-X", "PUT")], put)],
          [("repos/o/r/contents/tools/versions.yml", "build/bump-wp-cli-3.0.1", bump(text, "wp-cli", "3.0.1", got[0]["sha512"]))])
    check("C2: titled as a build(deps) bump, from main",
          [a[a.index("--title") + 1] for a, _ in calls if a[0] == "pr"] + [a[5] for a, _ in calls if a[:3] == ("api", "-X", "POST")],
          ["build(deps): bump wp-cli to 3.0.1", "ref=refs/heads/build/bump-wp-cli-3.0.1"])
    print("all tests passed" if not fails else f"{len(fails)} failed")
    return 1 if fails else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    if argv[:1] == ["plan"]:
        with open(VERSIONS, encoding="utf-8") as fh:
            print(json.dumps(plan(fh.read(), latest_release, fetch), indent=2))
        return 0
    if argv[:1] == ["open"] and "--plan" in argv[:-1]:
        with open(argv[argv.index("--plan") + 1], encoding="utf-8") as fh:
            items = json.load(fh)
        open_bumps(os.environ["GITHUB_REPOSITORY"], items)
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
