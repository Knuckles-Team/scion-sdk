#!/usr/bin/env bash
# The whole suite in two steps. The heavy tests build a distribution from this checkout, and one
# of them puts a stray file into it, so they run alone after everything else, never beside
# parallel workers. SCION_TEST_WORKERS sets the workers of the first step (default 0: serial, which
# is what CI runs); a worker that is done takes tests from another one, so the long items of one
# file do not queue behind each other. Extra arguments go to both steps.
set -euo pipefail
workers="${SCION_TEST_WORKERS:-0}"
parallel=()
if [ "$workers" -gt 0 ]; then parallel=(-n "$workers" --dist worksteal); fi
run=(uv run --frozen --no-sync python -m pytest -q)
"${run[@]}" -m "not heavy" "${parallel[@]}" "$@"
"${run[@]}" -m heavy "$@"
