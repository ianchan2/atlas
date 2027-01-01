#!/usr/bin/env bash
# Companion Linux ARM64 build of the release used for the saved captures.
set -euo pipefail
test "$(uname -m)" = aarch64
cd "$RUNNER_TEMP"
archive=oss-cad-suite-linux-arm64-20261226.tgz
digest=daa1de49fd10e26443f07330f6ff6f0e6390a03ec27282536e528332f3be62b8
curl --fail --location --silent --show-error --retry 3 --max-time 360 \
    -o "$archive" "https://github.com/YosysHQ/oss-cad-suite-build/releases/download/2026-12-26/$archive"
printf '%s  %s\n' "$digest" "$archive" | sha256sum --check -
test ! -e oss-cad-suite
tar -xzf "$archive"
bin="$PWD/oss-cad-suite/bin"
test "$(cat oss-cad-suite/VERSION)" = 20261226
printf '%s  %s\n' "$digest" "$archive" > simulator.txt
for t in iverilog vvp; do
    "$bin/$t" -V > "$t.version" 2>&1
    head -1 "$t.version" | tee -a simulator.txt
    head -1 "$t.version" | grep -Eq 'version 14[.]0 .*g2ddf7887'
done
echo "IVL_BIN=$bin" >> "$GITHUB_ENV"
