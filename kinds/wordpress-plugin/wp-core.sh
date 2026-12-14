#!/usr/bin/env bash
# The WordPress the engine's wp-env sites run (#1148): the organisation's
# fixed version, this pack's `settings.wordpress.core`, for a repository whose
# .wp-env.json leaves `core` to wp-env (null or absent, which is whatever
# WordPress is newest that day). Prints the source for WP_ENV_CORE, which
# wp-env lays over its configuration: wordpress.org's zip of that version.
# Prints nothing, so wp-env keeps what it would take, when the repository
# pins a core of its own (in .wp-env.json or its .wp-env.override.json, at
# the root or in an environment of `env`),
# when it has no .wp-env.json, or when the setting is empty; a setting that
# is not a version (7.2, 7.2.1) fails. Raising the version is a change of
# the setting, on purpose; the weekly run (github.event_name schedule in
# plugin-tests-wp.yml) skips this and tries the newest WordPress.
#
#   core=$(bash wp-core.sh) && WP_ENV_CORE=$core npx wp-env start
#                        from the checkout (a setting that fails stops it)
#   wp-core.sh --test    self-test
set -euo pipefail

PACK=${PACK:-$(dirname "$0")/pack.yml}

core() {
  [ -f .wp-env.json ] || return 0
  local f
  for f in .wp-env.json .wp-env.override.json; do
    [ -f "$f" ] || continue
    # WP_ENV_CORE replaces every environment's core, so a pin in `env`
    # (development, tests) is a pin too.
    jq -e 'type == "object" and (.core != null or ([(.env // {}) | objects | .[] | objects | .core] | any(. != null)))' "$f" >/dev/null 2>&1 && return 0
  done
  local v
  v=$(python3 -I -c 'import sys, yaml
s = ((yaml.safe_load(open(sys.argv[1])) or {}).get("settings") or {}).get("wordpress") or {}
print(s.get("core") or "")' "$PACK")
  [ -n "$v" ] || return 0
  [[ $v =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || { echo "::error::wp-core.sh: settings.wordpress.core ($v) is not a WordPress version" >&2; return 2; }
  echo "https://wordpress.org/wordpress-$v.zip"
}

self_test() {
  local d failed=0 out
  d=$(mktemp -d); trap 'rm -rf "$d"' RETURN
  printf 'settings:\n  wordpress:\n    core: "7.2"\n' > "$d/pack.yml"
  mkdir "$d/r"; cd "$d/r"
  out=$(PACK=$d/pack.yml core); [ -z "$out" ] || { echo "FAIL no .wp-env.json: nothing"; failed=1; }
  printf '{"core": null}' > .wp-env.json
  out=$(PACK=$d/pack.yml core); [ "$out" = https://wordpress.org/wordpress-7.2.zip ] || { echo "FAIL core null: the fixed one ($out)"; failed=1; }
  printf '{"plugins": ["."]}' > .wp-env.json
  out=$(PACK=$d/pack.yml core); [ "$out" = https://wordpress.org/wordpress-7.2.zip ] || { echo "FAIL core absent: the fixed one"; failed=1; }
  printf '{"core": "WordPress/WordPress#6.8"}' > .wp-env.json
  out=$(PACK=$d/pack.yml core); [ -z "$out" ] || { echo "FAIL a pinned core stays"; failed=1; }
  printf '{"core": null}' > .wp-env.json; printf '{"core": "WordPress/WordPress#6.9", "port": 8890}' > .wp-env.override.json
  out=$(PACK=$d/pack.yml core); [ -z "$out" ] || { echo "FAIL an override's core stays"; failed=1; }
  rm .wp-env.override.json
  printf '{"core": null, "env": {"tests": {"core": "WordPress/WordPress#6.7"}}}' > .wp-env.json
  out=$(PACK=$d/pack.yml core); [ -z "$out" ] || { echo "FAIL an environment's core stays"; failed=1; }
  printf '{"core": null, "env": {"tests": {"port": 8899}}}' > .wp-env.json
  out=$(PACK=$d/pack.yml core); [ "$out" = https://wordpress.org/wordpress-7.2.zip ] || { echo "FAIL an environment without core: the fixed one"; failed=1; }
  printf 'settings:\n  wordpress:\n    core: "latest; rm -rf /"\n' > "$d/pack.yml"
  if (PACK=$d/pack.yml core >/dev/null 2>&1); then echo "FAIL a setting that is no version fails"; failed=1; fi
  printf 'settings: {}\n' > "$d/pack.yml"
  out=$(PACK=$d/pack.yml core); [ -z "$out" ] || { echo "FAIL no setting: nothing"; failed=1; }
  cd - >/dev/null
  [ "$failed" = 0 ] && echo "all tests passed"
  return "$failed"
}

if [ "${1:-}" = --test ]; then self_test; else core; fi
