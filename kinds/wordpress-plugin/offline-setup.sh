#!/usr/bin/env bash
# A plugin's tests never reach the internet (#1147): WordPress's outgoing
# HTTP is blocked on every wp-env site the engine starts (the integration
# and E2E suites of plugin-tests-wp.yml, the ways of "Test first", the
# autopilot's `make pre-pr`), so a test gives the same verdict on any runner
# at any hour.
#
# The block takes effect after `npx wp-env start` and before the first test
# (#1211): the repository's own setup, `.wp-env.json`'s
# `lifecycleScripts.afterStart`, runs during the start with the network (a
# plugin that installs its languages there, `wp language core install`,
# downloads them from wordpress.org). `block` then writes into both sites'
# wp-config.php (`cli`, the development site, and `tests-cli`, the tests
# site, with `wp config set`) `WP_HTTP_BLOCK_EXTERNAL` true and
# `WP_ACCESSIBLE_HOSTS` the local hosts and the hosts the repository names in
# its .github/review-policy.yml (`test-hosts`, plain host names: a wildcard
# or anything else is refused), and checks in each site that WordPress reads
# the block; the same two go into the PHPUnit library's copy of the tests
# site's config (`/wordpress-phpunit/wp-tests-config.php`, made during the
# start), when there is one. WordPress always reaches the site itself.
# `restore` deletes both constants from the sites and that copy again, for an environment that outlives the run
# (`make pre-pr` on a developer's machine, whose next start must have the
# network again); a site that is not running is left as it is. Idempotent.
#
#   offline-setup.sh block     from the checkout, after `npx wp-env start`
#   offline-setup.sh restore   from the checkout, before `npx wp-env stop`
#   offline-setup.sh apply     nothing: a dx.mk written before #1211 calls it
#                              before the start (the drift check lists it)
#   offline-setup.sh --test    self-test (`npx` stubbed on PATH)
set -euo pipefail

LOCAL=(localhost 127.0.0.1)
SITES=(cli tests-cli)
TESTS_CONFIG=/wordpress-phpunit/wp-tests-config.php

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

block() {
  local list site
  list=$(hosts) || { echo "::error::offline-setup.sh: .github/review-policy.yml's test-hosts is refused" >&2; return 2; }
  list=$(printf '%s\n' "${LOCAL[@]}" "$list" | awk 'NF && !seen[$0]++' | paste -sd, -)
  for site in "${SITES[@]}"; do
    npx wp-env run "$site" wp config set WP_HTTP_BLOCK_EXTERNAL true --raw --type=constant
    npx wp-env run "$site" wp config set WP_ACCESSIBLE_HOSTS "$list" --type=constant
    npx wp-env run "$site" wp eval 'exit( defined( "WP_HTTP_BLOCK_EXTERNAL" ) && true === WP_HTTP_BLOCK_EXTERNAL ? 0 : 1 );' \
      || { echo "::error::offline-setup.sh: the $site site does not read WP_HTTP_BLOCK_EXTERNAL after setting it; its tests would reach the internet" >&2; return 1; }
  done
  # wp-env copies the tests site's wp-config.php to the PHPUnit library's
  # wp-tests-config.php during the start: a suite that boots through
  # WP_TESTS_DIR (WP_UnitTestCase) reads that copy, so it gets the block too.
  # wp-env writes it as root and `run` is the host's user, so it is made
  # writable first (the CLI image gives that user passwordless sudo); where
  # it cannot be, the run says so and goes on: both sites are blocked and
  # checked above.
  if npx wp-env run tests-cli test -f "$TESTS_CONFIG" >/dev/null 2>&1; then
    if npx wp-env run tests-cli sh -c "test -w $TESTS_CONFIG || sudo -n chmod a+w $TESTS_CONFIG" >/dev/null 2>&1; then
      npx wp-env run tests-cli wp config set WP_HTTP_BLOCK_EXTERNAL true --raw --type=constant --config-file="$TESTS_CONFIG"
      npx wp-env run tests-cli wp config set WP_ACCESSIBLE_HOSTS "$list" --type=constant --config-file="$TESTS_CONFIG"
    else
      echo "::warning::offline-setup.sh: $TESTS_CONFIG cannot be written, so a suite that boots through WP_TESTS_DIR is not blocked from external HTTP (the sites are)" >&2
    fi
  fi
  echo "External HTTP blocked on both sites; reachable: $list"
}

restore() {
  local site name
  for site in "${SITES[@]}"; do
    for name in WP_HTTP_BLOCK_EXTERNAL WP_ACCESSIBLE_HOSTS; do
      npx wp-env run "$site" wp config delete "$name" --type=constant >/dev/null 2>&1 || true
    done
  done
  for name in WP_HTTP_BLOCK_EXTERNAL WP_ACCESSIBLE_HOSTS; do
    npx wp-env run tests-cli wp config delete "$name" --type=constant --config-file="$TESTS_CONFIG" >/dev/null 2>&1 || true
  done
}

self_test() {
  local d fail=0 rc me
  me=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")
  d=$(mktemp -d)
  mkdir -p "$d/bin" "$d/repo"
  # The stub: logs every call; `wp eval` fails when NOT_READ says WordPress
  # does not see the constant, `test -f` when NO_PHPUNIT says there is no
  # PHPUnit library's config, a write to that config before it was made
  # writable (NO_SUDO: it cannot be), any call when DOWN says wp-env is not
  # running.
  cat > "$d/bin/npx" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$LOG"
[ -z "${DOWN:-}" ] || exit 1
case "$*" in
  *" wp eval "*) [ -z "${NOT_READ:-}" ] ;;
  *" test -f "*) [ -z "${NO_PHPUNIT:-}" ] ;;
  *" sh -c test -w "*) [ -z "${NO_SUDO:-}" ] && : > "$WRITABLE" ;;
  *"--config-file="*) [[ "$*" == *" config delete "* || -f "$WRITABLE" ]] ;;
  *) : ;;
esac
STUB
  chmod +x "$d/bin/npx"
  t() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1 (want $3, got $2)"; fail=1; fi; }
  each() {
    : > "$d/log"
    rc=0
    rm -f "$d/writable"
    (cd "$d/repo" && PATH="$d/bin:$PATH" LOG="$d/log" WRITABLE="$d/writable" bash "$me" "$@" >/dev/null 2>"$d/err") || rc=$?
  }

  each block
  t "block succeeds" "$rc" 0
  t "external HTTP blocked on both sites" "$(grep -c 'config set WP_HTTP_BLOCK_EXTERNAL true --raw --type=constant$' "$d/log")" 2
  t "and in the PHPUnit library's copy of the tests site's config" "$(grep -c '^wp-env run tests-cli wp config set WP_[A-Z_]* .* --config-file=/wordpress-phpunit/wp-tests-config.php$' "$d/log")" 2
  t "the development site" "$(grep -c '^wp-env run cli wp config set WP_HTTP_BLOCK_EXTERNAL' "$d/log")" 1
  t "the tests site" "$(grep -c '^wp-env run tests-cli wp config set WP_HTTP_BLOCK_EXTERNAL true --raw --type=constant$' "$d/log")" 1
  t "the local hosts only" "$(grep -c 'config set WP_ACCESSIBLE_HOSTS localhost,127.0.0.1 --type=constant' "$d/log")" 3
  t "each site checked" "$(grep -c ' wp eval ' "$d/log")" 2
  t "nothing written into the checkout" "$(find "$d/repo" -mindepth 1 | wc -l | tr -d ' ')" 0

  mkdir -p "$d/repo/.github"; printf 'test-hosts: [api.example.com, localhost]\n' > "$d/repo/.github/review-policy.yml"
  each block
  t "the repository's hosts are added once" "$(grep -c 'WP_ACCESSIBLE_HOSTS localhost,127.0.0.1,api.example.com --type' "$d/log")" 3
  NO_SUDO=1 each block
  t "a PHPUnit config that cannot be made writable: the sites alone, and it succeeds" "$rc:$(grep -c -- 'config set .*--config-file' "$d/log")" "0:0"
  t "saying so" "$(grep -c 'cannot be written' "$d/err")" 1
  NO_PHPUNIT=1 each block
  t "no PHPUnit library: the sites alone, and it succeeds" "$rc:$(grep -c -- '--config-file' "$d/log")" "0:0"

  NOT_READ=1 each block
  t "a site that does not read the block fails" "$rc" 1
  t "saying so" "$(grep -c 'does not read WP_HTTP_BLOCK_EXTERNAL' "$d/err")" 1

  printf 'test-hosts: ["*.example.com"]\n' > "$d/repo/.github/review-policy.yml"
  each block
  t "a wildcard host is refused" "$rc" 2
  t "before any site is touched" "$(wc -l < "$d/log" | tr -d ' ')" 0
  printf 'test-hosts: ["https://x.com"]\n' > "$d/repo/.github/review-policy.yml"
  each block
  t "a URL is refused" "$rc" 2

  each restore
  t "restore deletes both constants from both sites and the PHPUnit copy" "$(grep -c 'config delete WP_[A-Z_]* --type=constant' "$d/log")" 6
  DOWN=1 each restore
  t "restore with no site running succeeds" "$rc" 0

  each apply
  t "apply (an older dx.mk) does nothing" "$rc:$(wc -l < "$d/log" | tr -d ' ')" "0:0"

  rm -rf "$d"
  if [ "$fail" -eq 0 ]; then echo "all tests passed"; else return 1; fi
}

case "${1:-}" in
  --test) self_test ;;
  block) block ;;
  restore) restore ;;
  apply) echo "offline-setup.sh: the block is written after \`npx wp-env start\` (\`block\`, #1211); this dx.mk is older and runs its tests online until it is synced" ;;
  *) echo "usage: offline-setup.sh block|restore|--test" >&2; exit 2 ;;
esac
