#!/usr/bin/env bash
# The Docker images a plugin's wp-env starts, from the organisation's mirror
# (#1277): Docker Hub rate-limits anonymous pulls per IP, and GitHub's runners
# share theirs, so a plugin's wp-env jobs could go red before any test ran.
# The list is this pack's images.yml (its header says what each key means).
#
#   images.sh mirror   copies each listed image from Docker Hub to the mirror,
#                      under the same name and tag, one per PHP of the pack
#                      where it names `{php}` (image-mirror.yml, logged in to
#                      ghcr.io); each is tried three times, DX_MIRROR_WAIT
#                      seconds apart (30), and checked there after; one that
#                      could not be copied fails the run, naming it, after
#                      the others were tried
#   images.sh pull     from the checkout, before `npx wp-env start`
#                      (offline-setup.sh apply, with DX_IMAGES_PULL=true), the
#                      autopilot's pre-pr steps and Test first's ways
#                      (autopilot.yml, scripts/repro-run.sh, #1287): pulls each
#                      listed image the site runs from the mirror and tags it
#                      under its Docker Hub name, so wp-env pulls nothing; one
#                      the mirror lacks is left to wp-env, which pulls it from
#                      Docker Hub as before, with a warning that names it.
#                      Never fails the job.
#   images.sh --test   self-test (`docker` stubbed on PATH)
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
LIST=${DX_IMAGES:-$HERE/images.yml}
PACK=${PACK:-$HERE/pack.yml}

# "<mirror> <docker hub reference>" per line. WHICH is `mirror` (every PHP of
# the pack) or `site` (the site's PHP; with none known, the `{php}` images
# are left to wp-env).
images() {
  local which=$1 php=
  if [ "$which" = site ]; then
    php=${WP_ENV_PHP_VERSION:-}
    local f
    for f in .wp-env.override.json .wp-env.json; do
      [ -z "$php" ] && [ -f "$f" ] || continue
      php=$(jq -r 'if type == "object" and (.phpVersion | type) == "string" then .phpVersion else "" end' "$f" 2>/dev/null || true)
    done
  fi
  python3 -I -c '
import re, sys, yaml
which, php, lst, pack = sys.argv[1:5]
data = yaml.safe_load(open(lst)) or {}
mirror = data.get("mirror") or ""
ref = re.compile(r"^[a-z0-9][a-z0-9._/-]*:[A-Za-z0-9._{}-]+$")
version = re.compile(r"^[0-9]+\.[0-9]+$")
if not re.match(r"^[a-z0-9.-]+(/[a-z0-9._-]+)+$", mirror):
    sys.exit(f"images.yml: mirror {mirror!r} is not a registry path")
if which == "mirror":
    s = ((yaml.safe_load(open(pack)) or {}).get("settings") or {}).get("php") or {}
    phps = sorted({str(s[k]) for k in ("tools", "minimum") if s.get(k)})
else:
    # A site PHP that is no X.Y leaves only the {php} images to wp-env.
    phps = [php] if version.match(php) else []
for p in phps:
    if not version.match(p):
        sys.exit(f"images.yml: PHP {p!r} is not a version")
for image in data.get("images") or []:
    if not isinstance(image, str) or not ref.match(image):
        sys.exit(f"images.yml: {image!r} is not a name:tag")
    for one in ([image.replace("{php}", p) for p in phps] if "{php}" in image else [image]):
        print(mirror, one)' "$which" "$php" "$LIST" "$PACK"
}

# docker.io's name of IMAGE (an official image lives under library/).
source_of() { case "$1" in */*) echo "docker.io/$1" ;; *) echo "docker.io/library/$1" ;; esac; }

mirror() {
  local list mirror image failed=() i ok
  list=$(images mirror) || { echo "::error::images.sh: $LIST is refused" >&2; return 2; }
  while read -r mirror image; do
    [ -n "$image" ] || continue
    ok=
    for i in 1 2 3; do
      if docker buildx imagetools create --tag "$mirror/$image" "$(source_of "$image")" </dev/null \
         && docker buildx imagetools inspect "$mirror/$image" </dev/null >/dev/null; then ok=1; break; fi
      [ "$i" = 3 ] || sleep "${DX_MIRROR_WAIT:-30}"
    done
    if [ -n "$ok" ]; then echo "copied $image to $mirror/$image"; else failed+=("$image"); fi
  done <<<"$list"
  if [ "${#failed[@]}" -gt 0 ]; then
    echo "::error::images.sh: could not copy to the mirror: ${failed[*]}" >&2
    return 1
  fi
}

pull() {
  local list mirror image
  list=$(images site) || { echo "::warning::images.sh: $LIST is refused: wp-env pulls its images from Docker Hub" >&2; return 0; }
  while read -r mirror image; do
    [ -n "$image" ] || continue
    if docker pull --quiet "$mirror/$image" </dev/null >/dev/null && docker tag "$mirror/$image" "$image"; then
      echo "$image: from $mirror/$image"
    else
      echo "::warning::images.sh: $image is not in the mirror ($mirror/$image): wp-env pulls it from Docker Hub, whose anonymous pulls are rate-limited"
    fi
  done <<<"$list"
}

self_test() {
  local d fail=0 rc out
  d=$(mktemp -d)
  mkdir -p "$d/bin" "$d/repo"
  cat > "$d/bin/docker" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$LOG"
case " $* " in *" $FAIL "*) [ -z "$FAIL" ] ;; *) : ;; esac
STUB
  chmod +x "$d/bin/docker"
  printf 'settings:\n  php:\n    tools: "8.5"\n    minimum: "8.3"\n' > "$d/pack.yml"
  printf 'mirror: ghcr.io/o\nimages:\n  - mariadb:lts\n  - wordpress:cli-php{php}\n  - me/tool:1\n' > "$d/images.yml"
  t() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1 (want $3, got $2)"; fail=1; fi; }
  each() {
    : > "$d/log"; rc=0
    out=$(cd "$d/repo" && PATH="$d/bin:$PATH" LOG="$d/log" DX_IMAGES="$d/images.yml" PACK="$d/pack.yml" DX_MIRROR_WAIT=0 bash "$HERE/images.sh" "$@" 2>&1) || rc=$?
  }

  FAIL='' each mirror
  t "mirror succeeds" "$rc" 0
  t "one copy per image and PHP" "$(grep -c '^buildx imagetools create' "$d/log")" 4
  t "an official image from library/" "$(grep -c '^buildx imagetools create --tag ghcr.io/o/mariadb:lts docker.io/library/mariadb:lts$' "$d/log")" 1
  t "the minimum's PHP too" "$(grep -c 'create --tag ghcr.io/o/wordpress:cli-php8.3 docker.io/library/wordpress:cli-php8.3$' "$d/log")" 1
  t "another's under its name" "$(grep -c 'create --tag ghcr.io/o/me/tool:1 docker.io/me/tool:1$' "$d/log")" 1
  FAIL=ghcr.io/o/mariadb:lts each mirror
  t "one that cannot be copied fails" "$rc" 1
  t "naming it" "$(grep -c '::error::.*mariadb:lts' <<<"$out")" 1
  t "tried three times, the others still" "$(grep -c '^buildx imagetools create' "$d/log")" 6

  FAIL='' WP_ENV_PHP_VERSION=8.5 each pull
  t "pull succeeds" "$rc" 0
  t "from the mirror" "$(grep -c '^pull --quiet ghcr.io/o/' "$d/log")" 3
  t "under Docker Hub's name" "$(grep -c '^tag ghcr.io/o/wordpress:cli-php8.5 wordpress:cli-php8.5$' "$d/log")" 1
  FAIL=ghcr.io/o/me/tool:1 WP_ENV_PHP_VERSION=8.5 each pull
  t "one the mirror lacks does not fail" "$rc" 0
  t "warned, by name" "$(grep -c '^::warning::.*me/tool:1' <<<"$out")" 1
  t "and not tagged" "$(grep -c '^tag ghcr.io/o/me/tool:1' "$d/log")" 0
  printf '{"phpVersion": "8.4"}' > "$d/repo/.wp-env.json"
  FAIL='' each pull
  t "the checkout's PHP without WP_ENV_PHP_VERSION" "$(grep -c '^tag ghcr.io/o/wordpress:cli-php8.4 ' "$d/log")" 1
  rm "$d/repo/.wp-env.json"
  FAIL='' each pull
  t "no PHP known: the {php} images left to wp-env" "$(grep -c 'cli-php' "$d/log")" 0
  FAIL='' WP_ENV_PHP_VERSION='8.5; x' each pull
  t "a PHP that is no version: the {php} images left to wp-env" "$(grep -c 'cli-php' "$d/log")" 0
  t "the others still from the mirror" "$(grep -c '^tag ghcr.io/o/mariadb:lts mariadb:lts$' "$d/log")" 1
  printf 'mirror: ghcr.io/o\nimages: ["x:1; rm -rf /"]\n' > "$d/images.yml"
  FAIL='' each pull
  t "a list that is refused still never fails the job" "$rc" 0
  FAIL='' each mirror
  t "but fails the mirror" "$rc" 2

  rm -rf "$d"
  if [ "$fail" -eq 0 ]; then echo "all tests passed"; else return 1; fi
}

case "${1:-}" in
  --test) self_test ;;
  mirror) mirror ;;
  pull) pull ;;
  *) echo "usage: images.sh mirror|pull|--test" >&2; exit 2 ;;
esac
