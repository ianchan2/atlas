#!/usr/bin/env bash
# This job has no publishing step. Keep every stage separate on the ephemeral disk.
set -euo pipefail
test "$GITHUB_EVENT_NAME" = workflow_dispatch
test "$GITHUB_REF" = refs/heads/main
test "$REVIEWED" = "$GITHUB_SHA"
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
T=tt_um_ianchan2_proto
W="$PWD/hardening/portability"
H="$PWD/hardening/repair"
G="$W/guide"; B="$W/before"; E="$W/edit"; S="$W/screens"
X="$W/export"; M="$W/magic"; C="$W/conditional"
D="$RUNNER_TEMP/proof"
mkdir "$D"
cp "$G/inputs.json" "$W/flow-eco1/lock.json" "$H/reports.sha256" "$D/"
# Reproduce six OpenROAD threads even on a four-core host. Only the current
# run directory and the read-only kit are visible to the design tools.
cad=(docker run --rm --network=none --pull=never --platform=linux/arm64
     -v "$PDK_ROOT:$PDK_ROOT:ro" -e PDK_ROOT -e _OPENLANE_MAX_CORES=6)
lane() (
    cd "$1"
    test ! -e route.log
    mapfile -t args < args
    echo "$(date -u) starting ${PWD##*/} ${args[*]}"
    df -h .
    rc=0; next=0
    "${cad[@]}" -v "$PWD:$PWD" -w "$PWD" "$IMAGE" python3 -m librelane "${args[@]}" >route.log 2>&1 &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
        sleep 10
        if (( SECONDS >= next )); then
            echo "$(date -u) ${PWD##*/} $(du -sh src | cut -f1)"
            tail -2 route.log | cut -c1-190
            next=$((SECONDS + 120))
        fi
    done
    wait "$pid" || rc=$?
    echo "$rc" >route.exit
    echo "$(date -u) ${PWD##*/} exit $rc"
    tail -12 route.log | cut -c1-190
    test "$rc" = "${2:-0}"
)
handoff() { python3 -IB "$H/handoff.py" "$1" "$2" "$3" "$PDK_ROOT" "${@:4}"; }
repair() { python3 -IB "$H/repair.py" "$1" "$B" "$E" "$PDK_ROOT" --fresh; }
printf '%s\n' --pdk-root "$PDK_ROOT" --pdk "$PDK" --run-tag compare \
    --to OpenROAD.GlobalRouting src/config_merged.json > "$G/args"
lane "$G"
bash ci/hosted/rails.sh guide "$G"
grep -m1 'OpenROAD will use 6 threads' "$G/route.log"
handoff finish "$G" "$B"
lane "$B"
repair prepare
"${cad[@]}" -v "$E:$E" -w "$E" -e HOME=/tmp "$IMAGE" \
    openroad -no_init -no_splash -exit -threads 4 add.tcl > "$E/add.log" 2>&1 || {
        tail -30 "$E/add.log"; exit 1;
    }
repair resume
lane "$E"
repair check
bash ci/hosted/rails.sh edit "$E"
python3 -IB "$H/screens.py" "$E" "$S" "$PDK_ROOT"
for d in "$S"/atlas_nom_*; do
    "${cad[@]}" -v "$E:$E:ro" -v "$d:$d" -w "$d" -e HOME="$d" \
        "$IMAGE" sta -no_splash -exit run.tcl > "$d/sta.log" 2>&1 || {
            tail -15 "$d/sta.log"; exit 1;
        }
    grep '^F4_FLOW_\(WS\|ELEC\)' "$d/sta.log"
done
(cd "$S" && sha256sum -c "$H/reports.sha256")
python3 -IB ci/hosted/timing.py "$W" | tee "$D/timing.json"
handoff export "$E" "$X"
lane "$X"
F="$X/src/runs/compare/final"
cmp "$F/lef/$T.lef" "physical/$T.lef"
cmp "$F/nl/$T.nl.v" physical/gates.v
python3 -IB "$H/compare.py" "$F/gds/$T.gds" > "$D/stream.json"
handoff signoff "$X" "$M" --dates
# The stock pass MUST fail for the recorded reason. Verify both containment
# computations and the stock LVS run before even preparing the continuation.
lane "$M" 2
python3 -IB ci/hosted/qualify.py stock "$M" | tee "$D/stock.json"
handoff conditional "$M" "$C" --dates
lane "$C"
python3 -IB ci/hosted/qualify.py conditional "$M" "$C" | tee "$D/conditional.json"
python3 -IB ci/hosted/test_qualify.py "$M" "$C" | tee "$D/probes.txt"
echo "FINAL_DIR=$C/src/runs/compare/final" >> "$GITHUB_ENV"
echo 'Conditional result only. The stock Magic DRC failure remains.'
