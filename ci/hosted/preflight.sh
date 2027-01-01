#!/usr/bin/env bash
# Fetch public, fixed inputs on an ephemeral ARM runner. CAD has no network.
set -euo pipefail
test "$GITHUB_REPOSITORY" = ianchan2/jane-street-asic
test "$GITHUB_EVENT_NAME" = workflow_dispatch
test "$GITHUB_REF" = refs/heads/main
test "$REVIEWED" = "$GITHUB_SHA"
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
test "$(uname -m)" = aarch64
test "$RUNNER_ARCH" = ARM64
test -z "$(git status --porcelain)"
python3 -IB ci/verify.py
W="$PWD/hardening/portability"
LOCK="$W/flow-eco1/lock.json"
pin() { python3 -IB -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$LOCK" "$1"; }
export PDK_ROOT="$RUNNER_TEMP/pdk" PDK=ihp-sg13cmos5l
PDK_VERSION=$(pin pdk_revision)
python3 -m venv "$RUNNER_TEMP/tools"
"$RUNNER_TEMP/tools/bin/pip" install --disable-pip-version-check --no-cache-dir --quiet ciel==3.3.0
"$RUNNER_TEMP/tools/bin/ciel" enable --pdk "$PDK" --pdk-root "$PDK_ROOT" "$PDK_VERSION"
test "$(cat "$PDK_ROOT/$PDK/SOURCES")" = "IHP-Open-PDK $PDK_VERSION"
printf 'PDK_ROOT=%s\nPDK=%s\n' "$PDK_ROOT" "$PDK" >> "$GITHUB_ENV"
if [[ ${1:-} == --gates ]]; then
    echo "Gate replay kit $PDK $PDK_VERSION"
    exit 0
fi
test "$#" = 0
TT_SUPPORT="$GITHUB_WORKSPACE/support"
test "$(git -C "$TT_SUPPORT" rev-parse HEAD)" = "$(pin tt_support)"
IMAGE=ghcr.io/librelane/librelane@sha256:$(pin linux_arm64_digest)
echo "Reviewed main $GITHUB_SHA, support $(pin tt_support), PDK $PDK_VERSION, $IMAGE"
echo "Cores $(nproc)"
free -h
df -h "$PWD" "$RUNNER_TEMP"
docker version --format 'Docker {{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}}'
docker pull --platform=linux/arm64 "$IMAGE"
test "$(docker image inspect -f '{{.Os}}/{{.Architecture}} {{.Id}}' "$IMAGE")" = 'linux/arm64 sha256:fc9ecc2dae852a848da24d4e48946f00a1e3d5d807dda4dc735d28351b7d8db1'
docker image inspect -f '{{json .RepoDigests}} {{.Size}}' "$IMAGE"
G="$W/guide"
python3 -IB "$W/audit.py" "$W/flow-eco1" . "$PDK_ROOT/$PDK" "$TT_SUPPORT" --stage "$G"
test "$(sha256sum "$G/inputs.json" | cut -d' ' -f1)" = "$(pin input_id)"
docker run --rm --pull=never --platform=linux/arm64 --network=none \
  -v "$PDK_ROOT:$PDK_ROOT:ro" -v "$G:$G:ro" -w "$G" -e PDK_ROOT -e PDK "$IMAGE" \
  bash -ec 'test -r "$PDK_ROOT/$PDK/libs.tech/librelane/config.tcl"
            test -s src/config_merged.json
            python3 -c "import importlib.metadata as m; assert m.version(\"librelane\")==\"3.1.0\""
            for tool in openroad sta magic netgen yosys klayout; do command -v "$tool"; done
            openroad -version; yosys -V; nproc'
du -sh "$PDK_ROOT"
df -h "$PWD" "$RUNNER_TEMP"
printf 'IMAGE=%s\n' "$IMAGE" >> "$GITHUB_ENV"
echo 'PASS ARM64 tool and input compatibility. No design stages executed.'
