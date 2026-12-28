#!/usr/bin/env python3
"""The folder wp-env mounts the plugin under (#1815, kinds/wordpress-plugin/pack.yml).

wp-env mounts the current folder at `wp-content/plugins/<name>` where
`.wp-env.json` (or `.wp-env.override.json`, which wins, as wp-env merges
them) maps it: `"mappings": {"wp-content/plugins/<name>": "."}`. Without
such a mapping it mounts it under the working folder's name. The pack's
`integration` way and the `browser` way's `theme` command enter that
folder inside wp-env, so they ask this helper for its name.

  plugin-folder.py
        prints <name> when exactly one key `wp-content/plugins/<name>` of
        the merged `mappings` points at the current folder (`.`, `./`, or a
        path that resolves to it) and <name> is a plain folder name
        ([A-Za-z0-9._-]+, not `.` or `..`: it is put in a shell command);
        otherwise the working folder's name, as before. It never fails: a
        missing or broken file falls back too.
  plugin-folder.py --test
        self-test.
"""
import json
import os
import re
import sys
import tempfile

FILES = (".wp-env.json", ".wp-env.override.json")
PREFIX = "wp-content/plugins/"
SAFE = re.compile(r"^[A-Za-z0-9._-]+$")


def mappings(folder):
    """The `mappings` of FOLDER's wp-env files, the override's keys winning."""
    merged = {}
    for name in FILES:
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                data = json.loads(handle.read())
        except (OSError, ValueError):
            continue
        found = data.get("mappings") if isinstance(data, dict) else None
        if isinstance(found, dict):
            merged.update(found)
    return merged


def points_here(value, folder):
    if not isinstance(value, str) or not value:
        return False
    if value in (".", "./"):
        return True
    try:
        return os.path.realpath(os.path.join(folder, os.path.expanduser(value))) == os.path.realpath(folder)
    except (OSError, ValueError):
        return False


def plugin_folder(folder):
    fallback = os.path.basename(os.path.abspath(folder))
    try:
        names = [key[len(PREFIX):] for key, value in mappings(folder).items()
                 if isinstance(key, str) and key.startswith(PREFIX) and points_here(value, folder)]
    except Exception:  # noqa: BLE001 - never fail the command: fall back.
        return fallback
    if len(names) == 1 and SAFE.match(names[0]) and names[0] not in (".", ".."):
        return names[0]
    return fallback


def self_test():
    failures = []

    def case(label, files, expected, folder_name="example-plugin"):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, folder_name)
            os.mkdir(folder)
            os.mkdir(os.path.join(tmp, "other-plugin"))
            for name, text in files.items():
                with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
                    handle.write(text if isinstance(text, str) else json.dumps(text))
            got = plugin_folder(folder)
            if got != expected:
                failures.append(f"{label}: expected {expected!r}, got {got!r}")

    case("#1815 layout", {".wp-env.json": {"core": None, "mappings": {
        "wp-content/plugins/example-plugin-wordpress": ".",
        "wp-content/plugins/other-plugin": "../other-plugin"}}}, "example-plugin-wordpress")
    case("no file", {}, "example-plugin")
    case("broken file", {".wp-env.json": "{not json"}, "example-plugin")
    case("not an object", {".wp-env.json": [1, 2]}, "example-plugin")
    case("no mapping to .", {".wp-env.json": {"plugins": ["."]}}, "example-plugin")
    case("a mapping elsewhere only", {".wp-env.json": {"mappings": {
        "wp-content/plugins/other-plugin": "../other-plugin"}}}, "example-plugin")
    case("./ and a path resolving here", {".wp-env.json": {"mappings": {
        "wp-content/plugins/slug-a": "../example-plugin"}}}, "slug-a")
    case("./", {".wp-env.json": {"mappings": {"wp-content/plugins/slug-b": "./"}}}, "slug-b")
    case("override wins", {
        ".wp-env.json": {"mappings": {"wp-content/plugins/base-name": "."}},
        ".wp-env.override.json": {"mappings": {"wp-content/plugins/base-name": "../other-plugin",
                                               "wp-content/plugins/override-name": "."}}}, "override-name")
    case("unsafe name refused", {".wp-env.json": {"mappings": {
        "wp-content/plugins/x; rm -rf /": "."}}}, "example-plugin")
    case("dot-dot refused", {".wp-env.json": {"mappings": {"wp-content/plugins/..": "."}}}, "example-plugin")
    case("nested name refused", {".wp-env.json": {"mappings": {"wp-content/plugins/a/b": "."}}}, "example-plugin")
    case("two mappings to .", {".wp-env.json": {"mappings": {
        "wp-content/plugins/one": ".", "wp-content/plugins/two": "."}}}, "example-plugin")
    case("not a plugin key", {".wp-env.json": {"mappings": {"wp-content/themes/t": "."}}}, "example-plugin")
    case("non-string value", {".wp-env.json": {"mappings": {"wp-content/plugins/n": 1}}}, "example-plugin")

    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    print("plugin-folder.py: " + ("FAILED" if failures else "ok"))
    return 1 if failures else 0


def main(args):
    if args == ["--test"]:
        return self_test()
    if args:
        print(__doc__, file=sys.stderr)
        return 2
    print(plugin_folder(os.getcwd()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
