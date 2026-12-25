#!/usr/bin/env bash
# Build the release wheel and sdist from one commit, never from the working tree.
# Usage: PACK_PYTHONS="<python> [<python>...]" scripts/release_build.sh <commit> <out-dir>
# PACK_PYTHONS names an interpreter for each Python version, each with the locked dependencies of the SDK. The first builds
# the finished pack of the SDK's content before the wheel, the others build it again and compare; then the wheel is read as
# a start reads it. There is no wheel without its pack.
# The tree is exported with `git archive`, so ignored files (bytecode, caches) cannot enter the
# distribution; the build runs twice and the wheel and the sdist (normalized) must be byte-identical; then every file in
# each distribution is checked against the commit's tracked files. The out-dir also gets `package.sha256`.
set -euo pipefail
commit="${1:?commit}"
out="${2:?out-dir}"
read -ra pythons <<< "${PACK_PYTHONS:?the interpreters that build the content pack}"
repo="$(git rev-parse --show-toplevel)"
sha="$(git -C "$repo" rev-parse --verify "${commit}^{commit}")"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/src" "$work/again" "$out"
out="$(realpath "$out")"  # the build runs in another folder
normalize() { python3 "$repo/scripts/normalize_sdist.py" "$1" 0; }
git -C "$repo" archive "$sha" | tar -x -C "$work/src"
# The metadata names the commit; Arbora records a release only from these links.
python3 "$repo/scripts/source_links.py" stamp "$work/src" "$sha"
# The code of the commit builds, not the one that is installed.
pack() { (cd "$work" && PYTHONPATH="$work/src" PYTHONDONTWRITEBYTECODE=1 "$1" -P -c \
  'import sys; from scion_sdk.testing.pack_cli import main; sys.exit(main(sys.argv[1:]))' "${@:2}"); }
pack "${pythons[0]}" "$work/src" --content
for python in "${pythons[@]:1}"; do pack "$python" "$work/src" --content --check; done
# Exact build requirements: the release workflow has to make these bytes again.
build() { (cd "$work/src" && SOURCE_DATE_EPOCH=0 uv build "$1" --out-dir "$2" -q \
  --build-constraints scripts/build_requirements.txt --require-hashes); }
for kind in --wheel --sdist; do build "$kind" "$out"; build "$kind" "$work/again"; done
# The backend stamps sdist entries with the build time and the builder; rewrite them deterministically.
for sdist in "$out"/*.tar.gz "$work/again"/*.tar.gz; do normalize "$sdist"; done
for built in "$out"/*.whl "$out"/*.tar.gz; do
  cmp -s "$built" "$work/again/$(basename "$built")" || { echo "not reproducible: $built" >&2; exit 1; }
done
pack "${pythons[0]}" "$out"/*.whl
(cd "$repo" && python3 scripts/check_distribution_files.py "$sha" "$out"/*.whl "$out"/*.tar.gz \
  && python3 scripts/source_links.py check "$sha" "$out"/*.whl "$out"/*.tar.gz)
# The release of the tag is made with this file; nothing else is published.
(cd "$out" && sha256sum -- *.whl *.tar.gz > package.sha256)
echo "built from $sha"
