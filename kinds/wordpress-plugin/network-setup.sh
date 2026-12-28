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
#   3. the plugins the repository requires (#1846), its
#      `requires-plugins-from` in the order declared, each once, activated
#      with --network in one WP-CLI call before the plugin: REQUIRES when
#      the environment has it, else the checkout's caller of
#      plugin-tests-wp.yml (or plugin-checks-wp.yml) as scripts/pre-pr.py
#      required-plugins reads it; their slugs as scripts/required-plugins.sh
#      slugs validates them, with OWNER from the environment, else the
#      checkout's `origin`, else DiluxOne. One that cannot be activated
#      fails the set-up, naming them, before the plugin is activated;
#      nothing declared activates nothing more;
#   4. the plugin activated with --network, under the name wp-env mounts
#      it under (#1823): SLUG (the checkout's folder name), unless the
#      `mappings` of .wp-env.json, with .wp-env.override.json merged over
#      it as wp-env does, map exactly one `wp-content/plugins/<name>` to
#      the checkout itself (`.`, `./`, or a path whose real path is the
#      working folder): then <name>, held to the same folder-name pattern.
#      A file that is missing or not JSON leaves SLUG.
# Idempotent: "Test first" runs the way at the base and at the head.
#
#   network-setup.sh SLUG     from the checkout, after `npx wp-env start`
#   network-setup.sh --test   self-test (`npx` stubbed on PATH)
set -euo pipefail

wp() { npx wp-env run tests-cli wp "$@"; }

central=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)

# The slugs of the plugins the checkout requires (#1846), space-separated,
# in the order declared; nothing when none is declared. Fails, saying so,
# when they cannot be read or are not valid.
required_slugs() {
  local req owner url
  if [ -n "${REQUIRES:-}" ]; then
    req=$REQUIRES
  else
    req=$(python3 "$central/scripts/pre-pr.py" required-plugins .) \
      || { echo "::error::network-setup.sh: the required plugins (requires-plugins-from) of the checkout could not be read." >&2; return 1; }
  fi
  [ -n "$(printf '%s' "$req" | tr -d '[:space:],')" ] || return 0
  owner=${OWNER:-}
  if [ -z "$owner" ]; then
    url=$(git remote get-url origin 2>/dev/null || true)
    owner=${url%/*}; owner=${owner##*[:/]}
  fi
  REQUIRES=$req OWNER=${owner:-DiluxOne} bash "$central/scripts/required-plugins.sh" slugs \
    || { echo "::error::network-setup.sh: the required plugins (requires-plugins-from) are not valid; the error above says why." >&2; return 1; }
}

# The name wp-env mounts the checkout under, from the mappings of
# .wp-env.json and .wp-env.override.json (the override's entry winning);
# prints nothing when no single mapping points at the working folder.
mapped_name() {
  local here f maps='{}' m name value real found=()
  command -v jq >/dev/null 2>&1 || return 0
  here=$(pwd -P)
  for f in .wp-env.json .wp-env.override.json; do
    [ -f "$f" ] || continue
    m=$(jq -c 'if type == "object" and (.mappings | type) == "object" then .mappings else {} end' "$f" 2>/dev/null) || continue
    [ -n "$m" ] || continue
    maps=$(jq -cn --argjson a "$maps" --argjson b "$m" '$a + $b') || return 0
  done
  while IFS=$'\t' read -r name value; do
    [ -n "$name" ] && [ -n "$value" ] || continue
    case "$value" in
      . | ./) found+=("$name"); continue ;;
    esac
    real=$(cd -- "$value" 2>/dev/null && pwd -P) || continue
    [ "$real" = "$here" ] && found+=("$name")
  done < <(jq -r 'to_entries[]
      | select(.key | test("^wp-content/plugins/[^/]+/?$"))
      | select(.value | type == "string")
      | [(.key | sub("^wp-content/plugins/"; "") | sub("/$"; "")), .value] | @tsv' <<<"$maps" 2>/dev/null)
  [ "${#found[@]}" -eq 1 ] && printf '%s\n' "${found[0]}"
  return 0
}

setup() {
  local slug=${1:-} htaccess mapped required
  local -a slugs=()
  [[ "$slug" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "::error::network-setup.sh: not a plugin folder name: '$slug'" >&2; return 2; }
  mapped=$(mapped_name)
  if [ -n "$mapped" ]; then
    [[ "$mapped" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "::error::network-setup.sh: the .wp-env.json mapping names no plugin folder: '$mapped'" >&2; return 2; }
    slug=$mapped
  fi
  required=$(required_slugs) || return 1
  read -r -a slugs <<<"$required"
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
  if [ "${#slugs[@]}" -gt 0 ]; then
    wp plugin activate "${slugs[@]}" --network \
      || { echo "::error::The required plugins (${slugs[*]}) could not all be network-activated: WP-CLI's output above names the one that failed. $slug is not activated without them." >&2; return 1; }
  fi
  wp plugin activate "$slug" --network
}

self_test() {
  local d fail=0 rc script co
  script=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")
  d=$(mktemp -d)
  mkdir -p "$d/bin"
  # From a scratch folder: no caller of the folder it was started in is read.
  cd "$d"
  # The stub: logs every call; `is-installed --network` answers from a
  # state file the conversion writes, unless NO_NETWORK says it never takes.
  cat > "$d/bin/npx" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$LOG"
case "$*" in
  *"core is-installed --network"*) [ -f "$STATE" ] ;;
  *"core multisite-convert"*) [ -n "${NO_NETWORK:-}" ] || : > "$STATE" ;;
  *"plugin activate"*)
    if [ -n "${FAIL_ON:-}" ] && [[ " $* " == *" $FAIL_ON "* ]]; then echo "Error: '$FAIL_ON' not found." >&2; exit 1; fi ;;
  *"bash -c echo "*) printf '%s\n' "$*" | sed -n 's/.*echo \([A-Za-z0-9+\/=]*\) | base64 -d.*/\1/p' | base64 -d > "$HTACCESS" ;;
  *) : ;;
esac
STUB
  chmod +x "$d/bin/npx"
  local -a extra=()
  t() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1 (want $3, got $2)"; fail=1; fi; }
  each() {
    : > "$d/log"
    rc=0
    env -u REQUIRES -u OWNER PATH="$d/bin:$PATH" LOG="$d/log" STATE="$d/state" HTACCESS="$d/htaccess" "${extra[@]}" bash "$script" "$@" >/dev/null 2>"$d/err" || rc=$?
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

  # The name wp-env mounts the checkout under (#1823), from a checkout
  # folder named my-plugin.
  mkdir -p "$d/co/my-plugin" "$d/co/other"
  co=$d/co/my-plugin
  in_co() { pushd "$co" >/dev/null; each "$@"; popd >/dev/null; }
  activated() { grep 'plugin activate' "$d/log" | sed 's/.*plugin activate \(.*\) --network/\1/'; }
  : > "$d/state"
  echo '{"mappings":{"wp-content/plugins/my-plugin-wordpress":"."}}' > "$co/.wp-env.json"
  in_co my-plugin
  t "a mapping to . activates the mapped name" "$(activated)" my-plugin-wordpress
  echo '{"mappings":{"wp-content/plugins/my-plugin-wordpress":"../my-plugin"}}' > "$co/.wp-env.json"
  in_co my-plugin
  t "a mapping whose real path is the checkout activates the mapped name" "$(activated)" my-plugin-wordpress
  echo '{"plugins":["."]}' > "$co/.wp-env.json"
  in_co my-plugin
  t "no mapping keeps the given slug" "$(activated)" my-plugin
  echo '{"mappings":{"wp-content/plugins/other":"../other"}}' > "$co/.wp-env.json"
  in_co my-plugin
  t "a mapping of another plugin folder is ignored" "$(activated)" my-plugin
  echo 'not json' > "$co/.wp-env.json"
  in_co my-plugin
  t "a file that is not JSON keeps the given slug" "$(activated)" my-plugin
  t "and the set-up still succeeds" "$rc" 0
  echo '{"mappings":{"wp-content/plugins/a":".","wp-content/plugins/b":"./"}}' > "$co/.wp-env.json"
  in_co my-plugin
  t "two mappings of the checkout keep the given slug" "$(activated)" my-plugin
  echo '{"mappings":{"wp-content/plugins/my-plugin-wordpress":"."}}' > "$co/.wp-env.json"
  echo '{"mappings":{"wp-content/plugins/my-plugin-wordpress":"../other","wp-content/plugins/my-plugin-pro":"."}}' > "$co/.wp-env.override.json"
  in_co my-plugin
  t "the override's mapping wins" "$(activated)" my-plugin-pro
  rm -f "$co/.wp-env.override.json"
  echo '{"mappings":{"wp-content/plugins/x;rm -rf ~":"."}}' > "$co/.wp-env.json"
  in_co my-plugin
  t "a mapped name that is no folder name is refused" "$rc" 2
  t "before anything runs" "$(wc -l < "$d/log" | tr -d ' ')" 0
  echo '{"mappings":{"wp-content/plugins/my-plugin-wordpress":""}}' > "$co/.wp-env.json"
  in_co my-plugin
  t "an empty mapping is not the checkout" "$(activated)" my-plugin

  # The plugins the repository requires (#1846): activated with --network,
  # in the order declared, before the plugin; one that fails stops it.
  rm -f "$co/.wp-env.json"
  mkdir -p "$co/.github/workflows"
  printf '%s\n' 'jobs:' '  tests:' '    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7' '    with:' '      requires-plugins-from: |' '        base=DiluxOne/base-wp@main' '        extra=DiluxOne/extra-wp@main' > "$co/.github/workflows/tests.yml"
  extra=(REQUIRES=$'base=DiluxOne/base-wp@main\nextra=DiluxOne/extra-wp@main,base=DiluxOne/base-wp@main' OWNER=DiluxOne)
  in_co my-plugin
  t "#1846 the required plugins, once, in order, then the plugin" "$(grep 'plugin activate' "$d/log" | tr '\n' '|')" "wp-env run tests-cli wp plugin activate base extra --network|wp-env run tests-cli wp plugin activate my-plugin --network|"
  t "#1846 and it succeeds" "$rc" 0
  extra=(REQUIRES=base=DiluxOne/base-wp@main OWNER=DiluxOne FAIL_ON=base)
  in_co my-plugin
  t "#1846 a required plugin that cannot be activated fails" "$rc" 1
  t "#1846 naming it" "$(grep -c '::error::The required plugins (base)' "$d/err")" 1
  t "#1846 and the plugin is not activated" "$(grep -c 'activate my-plugin' "$d/log")" 0
  extra=(REQUIRES=base=Other/base-wp@main OWNER=DiluxOne)
  in_co my-plugin
  t "#1846 a required plugin of another owner is refused" "$rc" 1
  t "#1846 before anything runs" "$(wc -l < "$d/log" | tr -d ' ')" 0
  if python3 -c 'import yaml' 2>/dev/null; then
    extra=(OWNER=DiluxOne)
    in_co my-plugin
    t "#1846 without REQUIRES, the caller's requires-plugins-from" "$(activated | head -1)" "base extra"
  fi
  rm -rf "$co/.github"
  extra=()
  in_co my-plugin
  t "#1846 nothing declared activates the plugin alone" "$(activated)" my-plugin

  cd /
  rm -rf "$d"
  if [ "$fail" -eq 0 ]; then echo "all tests passed"; else return 1; fi
}

case "${1:-}" in
  --test) self_test ;;
  *) setup "$@" ;;
esac
