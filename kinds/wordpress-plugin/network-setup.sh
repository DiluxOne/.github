#!/usr/bin/env bash
# The tests site of a running wp-env turned into a subdirectory network with
# the plugin network-activated (#1032): what the "E2E (network)" job of
# .github/workflows/plugin-tests-wp.yml does before a network suite, for
# the `browser-network` way of kinds/wordpress-plugin/pack.yml, whose
# "Test first" check runs a spec of tests/e2e/network/ on it.
#
#   1. `wp core multisite-convert`, unless the site is a network already;
#      then checked: a database that already holds a network's tables
#      converts to nothing, so a site that is still no network fails here,
#      saying so, and the check reports the test as "could not run";
#   2. WordPress's own rewrite rules for a subdirectory network, written
#      into the container as base64 on the command line (a fixed text: no
#      input reaches the container's shell), or a site's /wp-admin/ is a
#      404 and a browser cannot reach the network's other sites;
#   3. the plugin, SLUG (the checkout's folder name, which wp-env mounts it
#      under), activated with --network.
# Idempotent: "Test first" runs the way at the base and at the head.
#
#   network-setup.sh SLUG     from the checkout, after `npx wp-env start`
#   network-setup.sh --test   self-test (`npx` stubbed on PATH)
set -euo pipefail

wp() { npx wp-env run tests-cli wp "$@"; }

setup() {
  local slug=${1:-} htaccess
  [[ "$slug" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "::error::network-setup.sh: not a plugin folder name: '$slug'" >&2; return 2; }
  wp core is-installed --network >/dev/null 2>&1 || wp core multisite-convert --title="Tests network"
  wp core is-installed --network >/dev/null 2>&1 \
    || { echo "::error::The tests site is not a network after converting it. WP-CLI's output above says why; the usual cause is a database that is not fresh (a wp-env volume kept from an earlier run, whose network already exists)." >&2; return 1; }
  htaccess=$(base64 -w0 <<'HTACCESS'
# BEGIN WordPress Multisite
RewriteEngine On
RewriteBase /
RewriteRule ^index\.php$ - [L]
RewriteRule ^([_0-9a-zA-Z-]+/)?wp-admin$ $1wp-admin/ [R=301,L]
RewriteCond %{REQUEST_FILENAME} -f [OR]
RewriteCond %{REQUEST_FILENAME} -d
RewriteRule ^ - [L]
RewriteRule ^([_0-9a-zA-Z-]+/)?(wp-(content|admin|includes).*) $2 [L]
RewriteRule ^([_0-9a-zA-Z-]+/)?(.*\.php)$ $2 [L]
RewriteRule . index.php [L]
# END WordPress Multisite
HTACCESS
)
  npx wp-env run tests-cli bash -c "echo $htaccess | base64 -d > /var/www/html/.htaccess"
  wp plugin activate "$slug" --network
}

self_test() {
  local d fail=0 got rc
  d=$(mktemp -d)
  mkdir -p "$d/bin"
  # The stub: logs every call; `is-installed --network` answers from a
  # state file the conversion writes, unless NO_NETWORK says it never takes.
  cat > "$d/bin/npx" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$LOG"
case "$*" in
  *"core is-installed --network"*) [ -f "$STATE" ] ;;
  *"core multisite-convert"*) [ -n "${NO_NETWORK:-}" ] || : > "$STATE" ;;
  *"bash -c echo "*) printf '%s\n' "$*" | sed -n 's/.*echo \([A-Za-z0-9+\/=]*\) | base64 -d.*/\1/p' | base64 -d > "$HTACCESS" ;;
  *) : ;;
esac
STUB
  chmod +x "$d/bin/npx"
  t() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1 (want $3, got $2)"; fail=1; fi; }
  each() {
    : > "$d/log"
    rc=0
    PATH="$d/bin:$PATH" LOG="$d/log" STATE="$d/state" HTACCESS="$d/htaccess" bash "${BASH_SOURCE[0]}" "$@" >/dev/null 2>"$d/err" || rc=$?
  }

  rm -f "$d/state"
  each my-plugin
  t "a single site is converted" "$(grep -c 'multisite-convert' "$d/log")" 1
  t "it succeeds" "$rc" 0
  t "the plugin is activated with --network" "$(grep -cx 'wp-env run tests-cli wp plugin activate my-plugin --network' "$d/log")" 1
  t "the rewrite rules are WordPress's subdirectory ones" "$(grep -c 'RewriteRule . index.php \[L\]' "$d/htaccess" 2>/dev/null)" 1
  t "activated after the network is there" "$(grep -n 'plugin activate' "$d/log" | cut -d: -f1)" "$(wc -l < "$d/log" | tr -d ' ')"

  each my-plugin
  t "a network already there is not converted again (base, then head)" "$(grep -c 'multisite-convert' "$d/log")" 0
  t "and it succeeds again" "$rc" 0

  rm -f "$d/state"
  NO_NETWORK=1 each my-plugin
  t "a conversion that leaves no network fails" "$rc" 1
  t "saying the site is not a network" "$(grep -c 'not a network after converting it' "$d/err")" 1
  t "and activates nothing" "$(grep -c 'plugin activate' "$d/log")" 0

  each 'x; rm -rf /'
  t "a slug that is no folder name is refused" "$rc" 2
  t "before anything runs" "$(wc -l < "$d/log" | tr -d ' ')" 0
  each ''
  t "no slug is refused" "$rc" 2

  rm -rf "$d"
  if [ "$fail" -eq 0 ]; then echo "all tests passed"; else return 1; fi
}

case "${1:-}" in
  --test) self_test ;;
  *) setup "$@" ;;
esac
