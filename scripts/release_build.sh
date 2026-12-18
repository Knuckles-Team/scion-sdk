#!/usr/bin/env bash
# Build the release wheel and sdist from one commit, never from the working tree.
# Usage: scripts/release_build.sh <commit> <out-dir>
# The tree is exported with `git archive`, so ignored files (bytecode, caches) cannot enter the
# distribution; the build runs twice and the wheels must be byte-identical; then every file in
# each distribution is checked against the commit's tracked files.
set -euo pipefail
commit="${1:?commit}"
out="${2:?out-dir}"
repo="$(git rev-parse --show-toplevel)"
sha="$(git -C "$repo" rev-parse --verify "${commit}^{commit}")"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/src" "$work/again" "$out"
git -C "$repo" archive "$sha" | tar -x -C "$work/src"
(cd "$work/src" && SOURCE_DATE_EPOCH=0 uv build --wheel --out-dir "$out" -q \
  && SOURCE_DATE_EPOCH=0 uv build --sdist --out-dir "$out" -q \
  && SOURCE_DATE_EPOCH=0 uv build --wheel --out-dir "$work/again" -q)
for wheel in "$out"/*.whl; do
  cmp -s "$wheel" "$work/again/$(basename "$wheel")" || { echo "wheel is not reproducible: $wheel" >&2; exit 1; }
done
(cd "$repo" && python3 scripts/check_distribution_files.py "$sha" "$out"/*.whl "$out"/*.tar.gz)
echo "built from $sha"
