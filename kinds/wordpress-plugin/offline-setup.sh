#!/usr/bin/env bash
# A plugin's tests never reach the internet (#1147): WordPress's outgoing
# HTTP is blocked on every wp-env site the engine starts (the integration
# and E2E suites of plugin-tests-wp.yml, the ways of "Test first", the
# autopilot's `make pre-pr`), so a test gives the same verdict on any runner
# at any hour.
#
# The block is a must-use plugin, offline-mu-plugin.php beside this script,
# that answers every request of WordPress to a host other than the site's
# own, the local hosts and the repository's `test-hosts` (its
# .github/review-policy.yml, plain host names: a wildcard or anything else is
# refused) with a WP_Error `dx_offline`. It is in both sites and in the PHPUnit
# library's install, which loads the tests site's wp-content. The
# repository's own setup runs during `npx wp-env start`, with the network
# (#1211): `.wp-env.json`'s `lifecycleScripts.afterStart` may install
# languages or a plugin from wordpress.org, so until `block` WP-CLI alone
# keeps the network.
#
#   offline-setup.sh apply     from the checkout, before `npx wp-env start`:
#                              mounts the plugin (in build/dx-offline/mu-plugins/,
#                              as wp-content/mu-plugins, #1248) and its folder
#                              (build/dx-offline/) through .wp-env.override.json,
#                              keeping every key the repository's own override
#                              has, with the hosts and the `setup` marker; with
#                              DX_IMAGES_PULL=true (set by plugin-tests-wp.yml's
#                              steps alone, never by a test), pulls the images
#                              wp-env starts
#                              from the organisation's mirror and tags them
#                              under their Docker Hub names (images.sh pull,
#                              #1277)
#   offline-setup.sh block     after `npx wp-env start`, before the first test:
#                              removes the marker, then checks in both sites
#                              that a request outside is refused and the
#                              allowed hosts are the expected ones; anything
#                              else fails the step
#   offline-setup.sh restore   after `npx wp-env stop`: the override as it was
#                              before `apply`, build/dx-offline/ gone, for a
#                              checkout that outlives the run (`make pre-pr`
#                              on a developer's machine)
#   offline-setup.sh --test    self-test (`npx` stubbed on PATH)
#
# A dx.mk written before #1211 runs `apply` alone: its tests are blocked, and
# WP-CLI keeps the network until the sync rewrites it. Idempotent.
set -euo pipefail

FILE=.wp-env.override.json
# The folder `apply` fills; `block` may run from another folder (the pre-pr's
# own wp-env, #1203), which DX_OFFLINE_DIR then names.
DIR=${DX_OFFLINE_DIR:-build/dx-offline}
WAS=$DIR/was.json
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
LOCAL=(localhost 127.0.0.1)
SITES=(cli tests-cli)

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
  mkdir -p "$DIR/state"
  if [ ! -f "$WAS" ]; then
    if [ -f "$FILE" ]; then printf '%s\n' "$was" > "$WAS"; else printf 'null\n' > "$WAS"; fi
  else
    # A second `apply` (Test first runs the way at the base and at the head)
    # starts again from the repository's own override.
    was=$(jq 'if . == null then {} else . end' "$WAS")
  fi
  mkdir -p "$DIR/mu-plugins"
  cp "$HERE/offline-mu-plugin.php" "$DIR/mu-plugins/dx-offline.php"
  # The mount point of everything the repository mounts in that folder, made
  # here, a folder for a folder and an empty file otherwise: wp-env's
  # containers start together and would race to create it in the shared
  # folder (#1253).
  local name src
  while IFS=$'\t' read -r name src; do
    [ -n "$name" ] && [ "$name" != dx-offline.php ] || continue
    if [ -d "$src" ]; then mkdir -p "$DIR/mu-plugins/$name"; else : > "$DIR/mu-plugins/$name"; fi
  done < <({ [ -f .wp-env.json ] && jq -c '.mappings // {}' .wp-env.json 2>/dev/null; jq -c '.mappings // {}' <<<"$was"; } \
    | jq -r 'to_entries[] | select(.key | test("^wp-content/mu-plugins/[^/]+$")) | [(.key | sub("^wp-content/mu-plugins/"; "")), (.value | tostring)] | @tsv' | sort -u)
  printf '%s\n' "$list" | awk 'NF' > "$DIR/state/hosts"
  : > "$DIR/state/setup"
  # wp-content/mu-plugins is a folder of the run, the runner's own, so the
  # cli container can still write a test's must-use plugins there; a mount
  # of the file alone has Docker create the folder as root (#1248). A
  # repository that maps the folder itself keeps it, the plugin mounted in.
  own=$(jq -r '(.mappings // {}) | has("wp-content/mu-plugins")' <<<"$was")
  if [ "$own" != true ] && [ -f .wp-env.json ]; then
    own=$(jq -r '(.mappings // {}) | has("wp-content/mu-plugins")' .wp-env.json 2>/dev/null || echo false)
  fi
  jq --arg dir "./$DIR/mu-plugins" --arg state "./$DIR/state" --argjson own "$own" \
    '.mappings = ((.mappings // {}) + (if $own then {"wp-content/mu-plugins/dx-offline.php": ($dir + "/dx-offline.php")} else {"wp-content/mu-plugins": $dir} end) + {"wp-content/dx-offline": $state})' <<<"$was" > "$FILE.dx"
  mv "$FILE.dx" "$FILE"
  # #1277: where the plugin workflows' step asks for it (DX_IMAGES_PULL=true,
  # not GITHUB_ACTIONS, which the tests inherit from the runner and must not
  # pull with), the images wp-env starts come from the organisation's mirror, tagged under their Docker Hub names, so the start
  # pulls nothing from Docker Hub (rate-limited per IP, shared by GitHub's
  # runners); one the mirror lacks is left to wp-env, with a warning. Never
  # fails the step.
  if [ "${DX_IMAGES_PULL:-}" = true ]; then bash "$HERE/images.sh" pull || true; fi
}

block() {
  local list want site
  [ -f "$DIR/state/hosts" ] && [ -f "$DIR/mu-plugins/dx-offline.php" ] \
    || { echo "::error::offline-setup.sh: block without apply: run \`offline-setup.sh apply\` before \`npx wp-env start\`" >&2; return 2; }
  rm -f "$DIR/state/setup"
  # The hosts the plugin must allow: the local ones, the repository's, and the
  # site's own (localhost under wp-env), in that order, once each.
  list=$(printf '%s\n' "${LOCAL[@]}" | cat - "$DIR/state/hosts" | awk 'NF && !seen[$0]++' | paste -sd, -)
  want="array( '${list//,/\', \'}' )"
  for site in "${SITES[@]}"; do
    npx wp-env run "$site" wp eval "
      if ( ! function_exists( 'dx_offline_hosts' ) ) { fwrite( STDERR, 'the must-use plugin is not loaded' ); exit( 1 ); }
      \$r = wp_remote_get( 'http://dx-offline-check.invalid/' );
      if ( ! is_wp_error( \$r ) || 'dx_offline' !== \$r->get_error_code() ) { fwrite( STDERR, 'a request outside is not refused' ); exit( 1 ); }
      \$missing = array_diff( $want, dx_offline_hosts() );
      if ( \$missing ) { fwrite( STDERR, 'not allowed: ' . implode( ', ', \$missing ) ); exit( 1 ); }
      foreach ( dx_offline_hosts() as \$h ) { if ( false !== apply_filters( 'pre_http_request', false, array(), 'http://' . \$h . '/' ) ) { fwrite( STDERR, 'refused: ' . \$h ); exit( 1 ); } }
    " || { echo "::error::offline-setup.sh: the $site site is not offline as it must be (above); its tests would reach the internet" >&2; return 1; }
  done
  echo "External HTTP blocked on both sites and in the PHPUnit install; reachable: $list and the site itself"
}

restore() {
  [ -f "$WAS" ] || { rm -rf "$DIR"; return 0; }
  if [ "$(cat "$WAS")" = null ]; then rm -f "$FILE"; else cp "$WAS" "$FILE"; fi
  rm -rf "$DIR"
}

self_test() {
  local d fail=0 rc me
  me=$HERE/$(basename "${BASH_SOURCE[0]}")
  d=$(mktemp -d)
  mkdir -p "$d/bin" "$d/repo"
  # The stub: logs every call; `wp eval` fails when NOT_OFFLINE says the site
  # is not blocked, and records whether the setup marker was still there.
  cat > "$d/bin/npx" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$LOG"
[ -f build/dx-offline/state/setup ] && echo "setup still there" >> "$LOG"
case "$*" in
  *" wp eval "*) [ -z "${NOT_OFFLINE:-}" ] ;;
  *) : ;;
esac
STUB
  chmod +x "$d/bin/npx"
  # docker, stubbed: any call is logged, so a test sees one (#1277).
  printf '#!/usr/bin/env bash\nprintf "docker %%s\\n" "$*" >> "$LOG"\n' > "$d/bin/docker"
  chmod +x "$d/bin/docker"
  t() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1 (want $3, got $2)"; fail=1; fi; }
  each() {
    : > "$d/log"
    rc=0
    (cd "$d/repo" && PATH="$d/bin:$PATH" LOG="$d/log" DX_IMAGES_PULL='' bash "$me" "$@" >/dev/null 2>"$d/err") || rc=$?
  }
  o() { jq -r "$1" "$d/repo/$FILE"; }

  each apply
  t "apply succeeds" "$rc" 0
  t "the must-use plugins' folder mounted" "$(o '.mappings["wp-content/mu-plugins"]')" "./$DIR/mu-plugins"
  t "its folder mounted" "$(o '.mappings["wp-content/dx-offline"]')" "./$DIR/state"
  t "the plugin is the kind's" "$(cmp -s "$HERE/offline-mu-plugin.php" "$d/repo/$DIR/mu-plugins/dx-offline.php" && echo same)" same
  t "no repository host" "$(wc -c < "$d/repo/$DIR/state/hosts" | tr -d ' ')" 0
  t "WP-CLI keeps the network for the start" "$([ -f "$d/repo/$DIR/state/setup" ] && echo yes)" yes
  t "no site touched before the start" "$(wc -l < "$d/log" | tr -d ' ')" 0
  GITHUB_ACTIONS=true each apply
  t "in GitHub Actions without DX_IMAGES_PULL, apply calls no docker" "$(grep -c '^docker' "$d/log")" 0

  each block
  t "block succeeds" "$rc" 0
  t "the marker is gone before any check" "$(grep -c 'setup still there' "$d/log")" 0
  t "both sites checked" "$(grep -c '^wp-env run cli wp eval\|^wp-env run tests-cli wp eval' "$d/log")" 2
  t "a request outside must be refused" "$(grep -c "dx-offline-check.invalid" "$d/log")" 2
  t "the expected hosts must be allowed" "$(grep -c "array( 'localhost', '127.0.0.1' )" "$d/log")" 2

  NOT_OFFLINE=1 each block
  t "a site that is not offline fails the step" "$rc" 1
  t "saying so" "$(grep -c 'is not offline as it must be' "$d/err")" 1

  each restore
  t "restore removes an override that was not there" "$([ -e "$d/repo/$FILE" ] || echo gone)" gone
  t "and the plugin's folder" "$([ -e "$d/repo/$DIR" ] || echo gone)" gone
  each block
  t "block without apply fails" "$rc" 2

  printf '{"port": 8890, "mappings": {"wp-content/plugins/base": "/x/base"}, "config": {"WP_DEBUG": true}}' > "$d/repo/$FILE"
  mkdir -p "$d/repo/.github"; printf 'test-hosts: [api.example.com, localhost]\n' > "$d/repo/.github/review-policy.yml"
  each apply; each apply
  t "the override's keys stay" "$(o '.port, .config.WP_DEBUG, .mappings["wp-content/plugins/base"]' | paste -sd' ' -)" "8890 true /x/base"
  t "the repository's hosts are written" "$(paste -sd, "$d/repo/$DIR/state/hosts")" "api.example.com,localhost"
  each block
  t "and each allowed once" "$(grep -c "array( 'localhost', '127.0.0.1', 'api.example.com' )" "$d/log")" 2
  each restore
  t "restore puts the repository's override back" "$(jq -c . "$d/repo/$FILE")" '{"port":8890,"mappings":{"wp-content/plugins/base":"/x/base"},"config":{"WP_DEBUG":true}}'

  printf 'test-hosts: ["*.example.com"]\n' > "$d/repo/.github/review-policy.yml"
  each apply
  t "a wildcard host is refused" "$rc" 2
  printf 'test-hosts: ["https://x.com"]\n' > "$d/repo/.github/review-policy.yml"
  each apply
  t "a URL is refused" "$rc" 2
  printf '[1]' > "$d/repo/$FILE"; rm -f "$d/repo/.github/review-policy.yml"
  each apply
  t "an override that is no object is refused" "$rc" 2

  rm -rf "$d"
  if [ "$fail" -eq 0 ]; then echo "all tests passed"; else return 1; fi
}

case "${1:-}" in
  --test) self_test ;;
  apply) apply ;;
  block) block ;;
  restore) restore ;;
  *) echo "usage: offline-setup.sh apply|block|restore|--test" >&2; exit 2 ;;
esac
