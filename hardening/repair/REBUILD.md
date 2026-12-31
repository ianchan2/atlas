# Rebuilding the exported block

Use a disposable project copy with the updated `repair.py`, `handoff.py`, `screens.py`, `reports.tcl` and `reports.sha256` together under `hardening/repair`. The Python scripts prepare or compare files. Each CAD command below runs separately. The arguments, handoff states and timing decks have been checked against archived records. **A clean physical run of this recipe remains untested.**

## Inputs and working directories

Use Python 3.10+, Bash, a local Linux arm64 LibreLane 3.1.0 image, the SG13CMOS5L kit and Tiny Tapeout support revisions in `hardening/portability/flow-eco1/lock.json`. Set `IMAGE` to the local image whose manifest digest matches `linux_arm64_digest`, `PDK_ROOT` to the kit parent and `TT_SUPPORT` to the support root. Use canonical absolute paths containing only letters, digits, slash, dot, underscore and hyphen. All mounts must resolve identically inside and outside the image. The reference used six visible CPUs, six OpenROAD flow threads and four threads for the manual edit.

From the copy's root, use new directories for every run. Keep the kit read-only. Check each exit before continuing.

```bash
set -euo pipefail
umask 077
export PDK_ROOT PDK=ihp-sg13cmos5l
H="$PWD/hardening/repair"
W="$PWD/hardening/portability"
G="$W/guide"; B="$W/before"; E="$W/edit"; S="$W/screens"
X="$W/export"; M="$W/magic"; C="$W/continued"
T=tt_um_ianchan2_proto
RUN=src/runs/compare
image_id=$(python3 -IB -c 'import json,sys; print(json.load(open(sys.argv[1]))["linux_arm64_digest"])' "$W/flow-eco1/lock.json")
test "$(docker image inspect -f '{{.Descriptor.digest}} {{.Os}}/{{.Architecture}}' "$IMAGE")" = "sha256:$image_id linux/arm64"
cad=(docker run --rm --network=none --pull=never --platform=linux/arm64
     -v "$PDK_ROOT:$PDK_ROOT:ro" -e PDK_ROOT)
lane() (
    cd "$1" || exit 1
    local_args=()
    while IFS= read -r arg; do local_args+=("$arg"); done < args
    "${cad[@]}" -v "$PWD:$PWD" -w "$PWD" "$IMAGE" python3 -m librelane "${local_args[@]}" > route.log 2>&1
)
handoff() { python3 -IB "$H/handoff.py" "$@" "$PDK_ROOT"; }
repair() { python3 -IB "$H/repair.py" "$1" "$B" "$E" "$PDK_ROOT" --fresh; }
python3 -IB "$W/audit.py" "$W/flow-eco1" . "$PDK_ROOT/$PDK" "$TT_SUPPORT" --stage "$G"
printf '%s\n' --pdk-root "$PDK_ROOT" --pdk "$PDK" --run-tag compare \
    --to OpenROAD.GlobalRouting src/config_merged.json > "$G/args"
lane "$G"
handoff finish "$G" "$B"
lane "$B"
```

The first invocation ends at 40. The second starts at 41 and originally ran through 60, including the failing pre-edit timing check. For a shorter, untested path, change only the finish `--to` value in the new `args` file to `OpenROAD.DetailedRouting` before invoking it. The repair consumes views through 47. Retain steps 05, 12, 30, 45 and 46. Do not use the earlier discarded floorplan.

## Apply the 19 changes and repeat extraction

```bash
repair prepare
"${cad[@]}" -v "$E:$E" -w "$E" -e HOME=/tmp "$IMAGE" \
    openroad -no_init -no_splash -exit -threads 4 add.tcl > "$E/add.log" 2>&1
repair resume
lane "$E"
repair check
```

`--fresh` ignores only 14 elapsed-time values when comparing state fingerprints. It preserves the measured values in the actual states. All other metrics and design checks still apply. The driver checks 34,476 retained placements, recovers both original netlists and resumes at 47 with the four edited views in the state from 46. Stop on drift. Starting from another ODB or changing branch names requires a new repair.

## Repeat the six block timing cases

```bash
python3 -IB "$H/screens.py" "$E" "$S" "$PDK_ROOT"
for d in "$S"/atlas_nom_*; do
    "${cad[@]}" -v "$E:$E:ro" -v "$d:$d" -w "$d" -e HOME="$d" \
        "$IMAGE" sta -no_splash -exit run.tcl > "$d/sta.log" 2>&1
done
(cd "$S" && shasum -a 256 -c "$H/reports.sha256")
```

Compare complete report bytes first. Investigate any difference, including tool formatting. Review effective SDC, propagated clock, annotation, setup checks, pulse width and electrical reports. Match both endpoint censuses (3,637 each, including 193 SRAM inputs), zero negative slack totals and the extrema in `evidence/layout.json`. The only 25 unannotated drivers were open clock loads. Both I/O budgets use the same nominal SPEF and the four pinned libraries per corner. The fast SRAM models are at −55 °C. Raw SPEF and SDF timestamps can differ. The repair driver checks their date-normalized hashes.

## Export and check

```bash
handoff export "$E" "$X"
lane "$X"
handoff signoff "$X" "$M"
rc=0
lane "$M" || rc=$?
test "$rc" = 2
python3 -IB evidence/check_markers.py
```

The signoff handoff checks the exported GDS, LEF, DEF and both netlists before Magic. Inspect `$M/route.log` and compare with `evidence/flow-exits.json`. Continue only if the sole deferred error is 355,400 Magic markers wholly inside SRAM and the recorded exception applies. The marker script checks the archive. The next handoff separately requires identical new raw and XML reports and verifies the stage 66 transition. Preserve the failed run.

```bash
handoff conditional "$M" "$C"
lane "$C"
F="$C/$RUN/final"
cmp "$F/gds/$T.gds" "physical/$T.gds"
cmp "$F/lef/$T.lef" "physical/$T.lef"
cmp "$F/nl/$T.nl.v" physical/gates.v
```

Only `ERROR_ON_MAGIC_DRC=false` changes for 67–76. Exit 0 still reports failed DRC. Netgen compares abstract DEF/LEF connectivity with powered Verilog. Verify post-fill VPWR and VGND connectivity, 392 supply rectangles against signal routes, antenna checks and zero routing violations independently. A changed export requires fresh acceptance, including gate checks.

## Stock digital precheck

Use a clean writable copy of the pinned support `precheck` and sibling `tech/ihp-sg13cmos5l/def` trees. Set `TT_CHECK` to their parent. Use the support requirements with Python 3.11.15, KLayout Python and CLI 0.30.14 and yowasp-yosys 0.63.0.0.post1107. The original ran Python on the host and the CLI in the pinned image with the same paths. Set `TT_PY` to that environment's absolute Python executable. Keep its bin directory and KLayout on PATH.

```bash
Q="$W/qualification"
mkdir "$Q" "$Q/tt_submission"
cp "$F/gds/$T.gds" "$F/lef/$T.lef" "$Q/tt_submission/"
cp "$F/nl/$T.nl.v" "$Q/tt_submission/$T.v"
cat > "$Q/info.yaml" <<'YAML'
project:
  top_module: tt_um_ianchan2_proto
  tiles: "8x4"
  clock_hz: 90000000
  analog_pins: 0
  uses_vapwr: false
YAML
(cd "$TT_CHECK/precheck" && "$TT_PY" -B precheck.py \
    --gds "$Q/tt_submission/$T.gds" --tech "$PDK" > "$Q/precheck.log" 2>&1)
```

This reproduces the local geometry manifest's five values. Require all ten names in `evidence/precheck.xml` once each without skips, errors or failures in `reports/results.xml`. Require zero items in the three `reports/drc_*.xml` databases and an active SRAM rule in the log. The separate PDK master polygon comparison across 27 layers is outside stock precheck.
