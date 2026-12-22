#!/usr/bin/env bash
# Build the release wheel and sdist from one commit, never from the working tree.
# Usage: scripts/release_build.sh <commit> <out-dir>
# The tree is exported with `git archive`, so ignored files (bytecode, caches) cannot enter the
# distribution; the build runs twice and the wheel and the sdist (normalized) must be byte-identical; then every file in
# each distribution is checked against the commit's tracked files.
set -euo pipefail
commit="${1:?commit}"
out="${2:?out-dir}"
repo="$(git rev-parse --show-toplevel)"
sha="$(git -C "$repo" rev-parse --verify "${commit}^{commit}")"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/src" "$work/again" "$out"
normalize() { python3 "$repo/scripts/normalize_sdist.py" "$1" 0; }
git -C "$repo" archive "$sha" | tar -x -C "$work/src"
# The metadata names the commit; Arbora records a release only from these links.
python3 "$repo/scripts/source_links.py" stamp "$work/src" "$sha"
(cd "$work/src" && SOURCE_DATE_EPOCH=0 uv build --wheel --out-dir "$out" -q \
  && SOURCE_DATE_EPOCH=0 uv build --sdist --out-dir "$out" -q \
  && SOURCE_DATE_EPOCH=0 uv build --wheel --out-dir "$work/again" -q \
  && SOURCE_DATE_EPOCH=0 uv build --sdist --out-dir "$work/again" -q)
# The backend stamps sdist entries with the build time and the builder; rewrite them deterministically.
for sdist in "$out"/*.tar.gz "$work/again"/*.tar.gz; do normalize "$sdist"; done
for built in "$out"/*.whl "$out"/*.tar.gz; do
  cmp -s "$built" "$work/again/$(basename "$built")" || { echo "not reproducible: $built" >&2; exit 1; }
done
(cd "$repo" && python3 scripts/check_distribution_files.py "$sha" "$out"/*.whl "$out"/*.tar.gz \
  && python3 scripts/source_links.py check "$sha" "$out"/*.whl "$out"/*.tar.gz)
echo "built from $sha"
