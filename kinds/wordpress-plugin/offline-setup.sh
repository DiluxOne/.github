#!/usr/bin/env bash
# A plugin's tests never reach the internet (#1147): WordPress's outgoing
# HTTP is blocked on every wp-env site the engine starts (the integration
# and E2E suites of plugin-tests-wp.yml, the ways of "Test first", the
# autopilot's `make pre-pr`), so a test gives the same verdict on any runner
# at any hour. `apply` merges into .wp-env.override.json, which wp-env lays
# over .wp-env.json, keeping every key the repository's own override has:
# `config.WP_HTTP_BLOCK_EXTERNAL` true and `config.WP_ACCESSIBLE_HOSTS` the
# local hosts and the hosts the repository names in its
# .github/review-policy.yml (`test-hosts`, plain host names: a wildcard or
# anything else is refused). WordPress always reaches the site itself.
# `restore` puts the override back as it was before `apply` (absent, or its
# own keys), for a checkout that outlives the run (`make pre-pr` on a
# developer's machine). Idempotent.
#
#   offline-setup.sh apply     from the checkout, before `npx wp-env start`
#   offline-setup.sh restore   from the checkout, after `npx wp-env stop`
#   offline-setup.sh --test    self-test
set -euo pipefail

FILE=.wp-env.override.json
WAS=build/dx-offline-was.json
LOCAL=(localhost 127.0.0.1)

# The repository's hosts, one per line; a host that is not a plain name
# fails the run.
hosts() {
  [ -f .github/review-policy.yml ] || return 0
  python3 -I -c '
import re, sys, yaml
data = yaml.safe_load(open(sys.argv[1])) or {}
hosts = (data.get("test-hosts") or []) if isinstance(data, dict) else []
name = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")
if not isinstance(hosts, list):
    sys.exit("test-hosts is not a list")
for h in hosts:
    if not isinstance(h, str) or not name.match(h):
        sys.exit(f"test-hosts: {h!r} is not a plain host name (no wildcard, no scheme, no port)")
    print(h)' .github/review-policy.yml
}

apply() {
  local was='{}' list
  list=$(hosts) || { echo "::error::offline-setup.sh: .github/review-policy.yml's test-hosts is refused" >&2; return 2; }
  if [ -f "$FILE" ]; then
    was=$(jq -e 'if type == "object" then . else error("not an object") end' "$FILE") \
      || { echo "::error::offline-setup.sh: $FILE is not a JSON object" >&2; return 2; }
  fi
  mkdir -p build
  if [ ! -f "$WAS" ]; then
    if [ -f "$FILE" ]; then printf '%s\n' "$was" > "$WAS"; else printf 'null\n' > "$WAS"; fi
  fi
  list=$(printf '%s\n' "${LOCAL[@]}" $list | awk 'NF && !seen[$0]++' | paste -sd, -)
  jq --arg hosts "$list" '.config = ((.config // {}) + {WP_HTTP_BLOCK_EXTERNAL: true, WP_ACCESSIBLE_HOSTS: $hosts})' <<<"$was" > "$FILE.dx"
  mv "$FILE.dx" "$FILE"
}

restore() {
  [ -f "$WAS" ] || return 0
  if [ "$(cat "$WAS")" = null ]; then rm -f "$FILE"; else cp "$WAS" "$FILE"; fi
  rm -f "$WAS"
}

self_test() {
  local d failed=0
  d=$(mktemp -d); trap 'rm -rf "$d"' RETURN
  (cd "$d" && apply) && jq -e '.config.WP_HTTP_BLOCK_EXTERNAL == true and .config.WP_ACCESSIBLE_HOSTS == "localhost,127.0.0.1"' "$d/$FILE" >/dev/null \
    || { echo "FAIL no override: external HTTP blocked, local hosts only"; failed=1; }
  (cd "$d" && restore) && [ ! -e "$d/$FILE" ] || { echo "FAIL restore removes an override that was not there"; failed=1; }
  printf '{"port": 8890, "config": {"WP_DEBUG": true}}' > "$d/$FILE"
  mkdir -p "$d/.github"; printf 'test-hosts: [api.example.com, localhost]\n' > "$d/.github/review-policy.yml"
  (cd "$d" && apply && apply) && jq -e '.port == 8890 and .config.WP_DEBUG == true and .config.WP_ACCESSIBLE_HOSTS == "localhost,127.0.0.1,api.example.com"' "$d/$FILE" >/dev/null \
    || { echo "FAIL the override's keys stay, the repository's hosts are added once"; failed=1; }
  (cd "$d" && restore) && [ "$(jq -c . "$d/$FILE")" = '{"port":8890,"config":{"WP_DEBUG":true}}' ] \
    || { echo "FAIL restore puts the repository's override back"; failed=1; }
  printf 'test-hosts: ["*.example.com"]\n' > "$d/.github/review-policy.yml"
  if (cd "$d" && apply 2>/dev/null); then echo "FAIL a wildcard host is refused"; failed=1; fi
  printf 'test-hosts: ["https://x.com"]\n' > "$d/.github/review-policy.yml"
  if (cd "$d" && apply 2>/dev/null); then echo "FAIL a URL is refused"; failed=1; fi
  printf '[1]' > "$d/$FILE"; rm -f "$d/.github/review-policy.yml"
  if (cd "$d" && apply 2>/dev/null); then echo "FAIL an override that is no object is refused"; failed=1; fi
  [ "$failed" = 0 ] && echo "all tests passed"
  return "$failed"
}

case "${1:-}" in
  --test) self_test ;;
  apply) apply ;;
  restore) restore ;;
  *) echo "usage: offline-setup.sh apply|restore|--test" >&2; exit 2 ;;
esac
