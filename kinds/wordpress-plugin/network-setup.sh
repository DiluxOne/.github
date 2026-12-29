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
#   3. the plugins the checkout declares in `requires-plugins-from`
#      (#1846), each activated with --network, in the order declared and
#      each once, as the "E2E (network)" job does: read with
#      REQUIRES when the environment has it, else the checkout's caller
#      as scripts/pre-pr.py required-plugins reads it, each `<slug>` held to the
#      pattern of scripts/required-plugins.sh (a slug that is no folder
#      name fails before anything runs); one that cannot be activated fails
#      the set-up, naming it, and the plugin is not activated, so the check
#      reports the test as "could not run". None declared: nothing here;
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

# The slugs of the checkout's `requires-plugins-from` (#1846), one per
# line, in the order declared and each once, read with the reader "Test
# first" and `make pre-pr` fetch them with (scripts/pre-pr.py
# required-plugins); each held to the folder-name pattern of
# scripts/required-plugins.sh. REQUIRES, when the environment has it, is
# read instead of the checkout's caller. Nothing when none is declared.
required_slugs() {
  local reader value entry slug seen=" "
  if [ -n "${REQUIRES:-}" ]; then
    value=$REQUIRES
  else
    reader=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../scripts" && pwd)/pre-pr.py
    value=$(python3 "$reader" required-plugins .) \
      || { echo "::error::network-setup.sh: could not read requires-plugins-from" >&2; return 1; }
  fi
  while IFS= read -r entry; do
    entry=$(printf '%s' "$entry" | tr -d '[:space:]')
    [ -n "$entry" ] || continue
    slug=${entry%%=*}
    [[ "$slug" =~ ^[a-z0-9][a-z0-9-]*$ ]] \
      || { echo "::error::network-setup.sh: requires-plugins-from names no plugin folder: '$entry'" >&2; return 2; }
    case "$seen" in *" $slug "*) continue ;; esac
    seen="$seen$slug "
    printf '%s\n' "$slug"
  done < <(printf '%s\n' "$value" | tr ',' '\n')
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
  local slug=${1:-} htaccess mapped required r
  [[ "$slug" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "::error::network-setup.sh: not a plugin folder name: '$slug'" >&2; return 2; }
  mapped=$(mapped_name)
  if [ -n "$mapped" ]; then
    [[ "$mapped" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "::error::network-setup.sh: the .wp-env.json mapping names no plugin folder: '$mapped'" >&2; return 2; }
    slug=$mapped
  fi
  required=$(required_slugs) || return $?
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
  while IFS= read -r r; do
    [ -n "$r" ] || continue
    wp plugin activate "$r" --network \
      || { echo "::error::network-setup.sh: the required plugin '$r' could not be network-activated" >&2; return 1; }
  done <<<"$required"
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
[ -n "${FAIL_SLUG:-}" ] && [ "$*" = "wp-env run tests-cli wp plugin activate $FAIL_SLUG --network" ] && exit 1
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

  # The required plugins (#1846), from a checkout whose tests.yml calls
  # plugin-tests-wp.yml with `requires-plugins-from`; FAIL_SLUG's
  # activation fails in the stub.
  mkdir -p "$d/req/my-plugin/.github/workflows"
  req() {
    printf 'jobs:\n  t:\n    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7\n    with:\n      requires-plugins-from: "%s"\n' "$1" \
      > "$d/req/my-plugin/.github/workflows/tests.yml"
    shift
    pushd "$d/req/my-plugin" >/dev/null; each "$@"; popd >/dev/null
  }
  acts() { grep 'plugin activate' "$d/log" | sed 's/.*plugin activate \(.*\) --network/\1/' | tr '\n' ' '; }
  : > "$d/state"
  req "base=DiluxOne/base@main" my-plugin
  t "one required plugin is activated first" "$(acts)" "base my-plugin "
  req "b=DiluxOne/b@main,a=DiluxOne/a@v1,b=DiluxOne/b@main" my-plugin
  t "two, in the order declared and each once" "$(acts)" "b a my-plugin "
  t "and it succeeds" "$rc" 0
  FAIL_SLUG=b req "b=DiluxOne/b@main,a=DiluxOne/a@v1" my-plugin
  t "one that cannot be activated fails the set-up" "$rc" 1
  t "naming it" "$(grep -c "the required plugin 'b' could not be network-activated" "$d/err")" 1
  t "and activates nothing more" "$(acts)" "b "
  req "Bad_Slug=DiluxOne/b@main" my-plugin
  t "a required slug that is no folder name is refused" "$rc" 2
  t "before anything runs" "$(wc -l < "$d/log" | tr -d ' ')" 0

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

  # REQUIRES, when the environment has it, is read instead of the
  # caller's `requires-plugins-from` (#1846).
  rm -f "$co/.wp-env.json"
  mkdir -p "$co/.github/workflows"
  printf '%s\n' 'jobs:' '  tests:' '    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7' '    with:' '      requires-plugins-from: other=DiluxOne/other-wp@main' > "$co/.github/workflows/tests.yml"
  extra=(REQUIRES=$'base=DiluxOne/base-wp@main\nextra=DiluxOne/extra-wp@main,base=DiluxOne/base-wp@main')
  in_co my-plugin
  t "#1846 REQUIRES over the caller, once, in order, then the plugin" "$(activated | tr '\n' ' ')" "base extra my-plugin "
  t "#1846 and it succeeds" "$rc" 0
  extra=(REQUIRES=base=DiluxOne/base-wp@main FAIL_ON=base)
  in_co my-plugin
  t "#1846 a required plugin of REQUIRES that cannot be activated fails" "$rc" 1
  t "#1846 naming it" "$(grep -c "the required plugin 'base' could not be network-activated" "$d/err")" 1
  t "#1846 and the plugin is not activated" "$(grep -c 'activate my-plugin' "$d/log")" 0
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
