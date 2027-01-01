#!/usr/bin/env bash
# Hash even partial evidence. A failed job is never a qualifying receipt.
set -euo pipefail
D="$RUNNER_TEMP/proof"
mkdir -p "$D"
git show -s --format='%H %T' HEAD > "$D/commit-tree.txt"
sha256sum SHA256SUMS > "$D/release.sha256"
printf 'job=%s status=%s run=%s attempt=%s\n' "$GITHUB_JOB" "$1" "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT" > "$D/job.txt"
if [[ -s "$RUNNER_TEMP/simulator.txt" ]]; then cp "$RUNNER_TEMP/simulator.txt" "$D/"; fi
if [[ -s "$RUNNER_TEMP/probe.txt" ]]; then cp "$RUNNER_TEMP/probe.txt" "$D/"; fi
if [[ "$1" != success ]]; then
    for log in hardening/portability/*/route.log "$RUNNER_TEMP"/gates/*/out.hex; do
        [[ -f "$log" ]] || continue
        name=$(basename "$(dirname "$log")")
        tail -30 "$log" | cut -c1-240 > "$D/$name-tail.txt"
    done
fi
(cd "$D"; sha256sum -- * > ../digest; mv ../digest SHA256SUMS)
