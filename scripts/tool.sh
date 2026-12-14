#!/usr/bin/env bash
# Installs a tool a check runs, at the one version tools/versions.yml gives
# it (#1068): the shared workflows and each kind's `make pre-pr` call this,
# so a workstation, the autopilot and CI run the same tool.
#
#   tool.sh <name> <dest>     downloads <name>'s file to <dest> (executable),
#                             after checking its SHA-512; a <dest> already
#                             holding that very file is kept, not downloaded
#   tool.sh version <name>    prints <name>'s version
#   tool.sh --test            self-test
#
# The file is downloaded beside <dest> and moved there only once its
# checksum matches: a download that does not match leaves nothing. TOOLS
# (default: tools/versions.yml beside this script) is the file it reads, one
# entry per tool, `key: value` on one line each.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
TOOLS=${TOOLS:-$HERE/../tools/versions.yml}

# field <name> <key>: the value of <key> in <name>'s entry, or nothing.
field() {
  awk -v tool="$1:" -v key="$2:" '
    /^[^ #]/ { inside = ($1 == tool) ; next }
    inside && $1 == key { $1 = ""; sub(/^ +/, ""); sub(/ +#.*$/, ""); print; exit }
  ' "$TOOLS"
}

sha512_of() {
  if command -v sha512sum >/dev/null 2>&1; then sha512sum "$1" | cut -d' ' -f1
  else shasum -a 512 "$1" | cut -d' ' -f1; fi
}

install_tool() {
  local name=$1 dest=$2 version url sum tmp
  version=$(field "$name" version); url=$(field "$name" url); sum=$(field "$name" sha512)
  if [ -z "$version" ] || [ -z "$url" ] || [ -z "$sum" ]; then
    echo "tool.sh: $name has no version, url and sha512 in $TOOLS" >&2; return 1
  fi
  if [ -f "$dest" ] && [ "$(sha512_of "$dest")" = "$sum" ]; then
    chmod 0755 "$dest"; echo "$name $version: $dest"; return 0
  fi
  url=${url//\{version\}/$version}
  mkdir -p "$(dirname "$dest")"
  tmp=$(mktemp "$dest.XXXXXX")
  if ! curl -fsSL --retry 3 -o "$tmp" "$url"; then
    rm -f "$tmp"; echo "tool.sh: could not download $name $version from $url" >&2; return 1
  fi
  if [ "$(sha512_of "$tmp")" != "$sum" ]; then
    rm -f "$tmp"; echo "tool.sh: $name $version from $url does not match its SHA-512 in $TOOLS" >&2; return 1
  fi
  chmod 0755 "$tmp" && mv -f "$tmp" "$dest"
  echo "$name $version: $dest"
}

if [ "${1:-}" = "--test" ]; then
  fail=0
  is() { if [ "$2" = "$3" ]; then echo "ok   $1"; else printf 'FAIL %s\n  want: %s\n  got:  %s\n' "$1" "$3" "$2"; fail=1; fi; }
  dir=$(mktemp -d)
  printf 'one\n' > "$dir/tool-1.0.bin"
  good=$(sha512_of "$dir/tool-1.0.bin")
  TOOLS="$dir/versions.yml"
  cat > "$TOOLS" <<YAML
# a comment
other:
  version: 9.9
  url: file://$dir/missing-{version}
  sha512: 00
tool:
  version: 1.0   # pinned
  url: file://$dir/tool-{version}.bin
  sha512: $good
bad:
  version: 1.0
  url: file://$dir/tool-{version}.bin
  sha512: 0123
YAML
  is "the version of one tool, not another's" "$(field tool version)" "1.0"
  is "its url, {version} left for the install" "$(field tool url)" "file://$dir/tool-{version}.bin"
  is "a tool it does not list has nothing" "$(field nope version)" ""
  out=$(install_tool tool "$dir/bin/tool" 2>&1); rc=$?
  is "a matching download is installed" "$rc $(cat "$dir/bin/tool")" "0 one"
  is "executable" "$([ -x "$dir/bin/tool" ] && echo yes)" "yes"
  is "and says what it installed" "$out" "tool 1.0: $dir/bin/tool"
  rm -f "$dir/tool-1.0.bin"
  is "a dest that holds that very file is kept" "$(install_tool tool "$dir/bin/tool" >/dev/null 2>&1; echo $?)" "0"
  printf 'one\n' > "$dir/tool-1.0.bin"
  rc=0; out=$(install_tool bad "$dir/bin/bad" 2>&1) || rc=$?
  is "a download that does not match fails" "$rc" "1"
  is "and leaves nothing behind" "$(ls "$dir/bin")" "tool"
  is "saying which checksum" "$(grep -c 'does not match its SHA-512' <<<"$out")" "1"
  rc=0; install_tool other "$dir/bin/other" >/dev/null 2>&1 || rc=$?
  is "a download that fails fails" "$rc" "1"
  rc=0; install_tool nope "$dir/bin/nope" >/dev/null 2>&1 || rc=$?
  is "a tool it does not list fails" "$rc" "1"
  rm -rf "$dir"
  TOOLS=$HERE/../tools/versions.yml
  is "the organisation's file pins WP-CLI with its checksum" "$(field wp-cli sha512 | grep -cE '^[0-9a-f]{128}$')" "1"
  [ "$fail" -eq 0 ] && echo "all tests passed"
  exit "$fail"
fi

case "${1:-}" in
  version) [ -n "${2:-}" ] || { echo "usage: tool.sh version <name>" >&2; exit 2; }; v=$(field "$2" version); [ -n "$v" ] || exit 1; echo "$v" ;;
  ""|-*) echo "usage: tool.sh <name> <dest> | version <name> | --test" >&2; exit 2 ;;
  *) [ -n "${2:-}" ] || { echo "usage: tool.sh <name> <dest>" >&2; exit 2; }; install_tool "$1" "$2" ;;
esac
