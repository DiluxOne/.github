#!/usr/bin/env bash
# wp-env's `multisite` set to false for the `browser-single` way of
# kinds/wordpress-plugin/pack.yml (#1132): a plugin whose .wp-env.json says
# `"multisite": true` still runs a spec of tests/e2e/single/ on a single
# site. Writes .wp-env.override.json, which wp-env merges over
# .wp-env.json, keeping every key the repository's own override has.
# Idempotent: "Test first" runs the way at the base and at the head.
#
#   single-site-setup.sh          from the checkout, before `npx wp-env start`
#   single-site-setup.sh --test   self-test
set -euo pipefail

setup() {
  local file=.wp-env.override.json was='{}'
  if [ -f "$file" ]; then
    was=$(jq -e 'if type == "object" then . else error("not an object") end' "$file") \
      || { echo "::error::single-site-setup.sh: $file is not a JSON object" >&2; return 2; }
  fi
  jq '. + {multisite: false}' <<<"$was" > "$file.dx"
  mv "$file.dx" "$file"
}

self_test() {
  local d failed=0
  d=$(mktemp -d); trap 'rm -rf "$d"' RETURN
  (cd "$d" && setup) && [ "$(jq -c . "$d/.wp-env.override.json")" = '{"multisite":false}' ] \
    || { echo "FAIL no override: multisite false"; failed=1; }
  printf '{"port": 8890, "multisite": true}' > "$d/.wp-env.override.json"
  (cd "$d" && setup && setup) && [ "$(jq -c . "$d/.wp-env.override.json")" = '{"port":8890,"multisite":false}' ] \
    || { echo "FAIL an override's keys are kept"; failed=1; }
  printf '[1]' > "$d/.wp-env.override.json"
  if (cd "$d" && setup 2>/dev/null); then echo "FAIL an override that is no object is refused"; failed=1; fi
  [ "$failed" = 0 ] && echo "all tests passed"
  return "$failed"
}

if [ "${1:-}" = --test ]; then self_test; else setup; fi
