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
  families.py --test
"""
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE / "families"
PIN = "PIN.yml"
# Where the list lives: always this repository, private, of the organisation.
LIST_REPO, LIST_FILE = ".families", "families.yml"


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
    for f in fails:
        print("FAIL", f)
    print(f"families.py: {'all checks pass' if not fails else str(len(fails)) + ' failed'}")
    return 1 if fails else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return _test()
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
