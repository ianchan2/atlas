# Rebuilding the exported block

Run from a disposable checkout. The 31 December 2026 reconstruction reached **step 65** from clean inputs. Wall time was about 53 minutes on one local machine, including a stop to investigate output library metadata. The physical tool never consumes the release GDS or gate netlist to build the design. The comparison steps use the originals as references. See [the record](../../evidence/rebuild.json).

## Inputs and working directories

Use Python 3.10+, Bash and the [locked inputs](../portability/flow-eco1/lock.json). The reference machine ran Docker 29.10.2 with six visible CPUs, six OpenROAD flow threads and four threads for the manual edit. Prepare the dependencies separately.

- Set `IMAGE` to a local tag for Linux arm64 LibreLane 3.1.0 from `ghcr.io/librelane/librelane@sha256:ba8fb4d80f3139dc02d0034c0f0f34b9cdcab6fc1db4bb0d6c87543b864b6a66`. Check the platform manifest digest, not the image config ID.
- Set `TT_SUPPORT` to the root of [tt-support-tools at 18d8371](https://github.com/TinyTapeout/tt-support-tools/tree/18d837117bb87eb958fb0bd8702b498aed1652f7).
- Use the prepared IHP kit from [Tiny Tapeout’s pinned Ciel setup](https://github.com/TinyTapeout/tt-gds-action/blob/cb8b42247b1281559588339aa31dc0229e10a273/precheck/action.yml#L46-L76). Use `ihp-sg13cmos5l` at `e73adb4045731ddec21634146d536380057f6a26`. Set `PDK_ROOT` to the kit parent. Symlinks must resolve inside that mount.

Use canonical absolute paths containing only letters, digits, slash, dot, underscore and hyphen. All mounted directories must resolve identically inside and outside the image.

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
python3 -IB - "$B/$RUN/60-openroad-irdropreport/state_out.json" <<'PYTHON'
import json, sys
m = json.load(open(sys.argv[1]))["metrics"]
pre = json.load(open("evidence/rebuild.json"))["original_failure_ns"]
for field, key in [("setup","setup__ws"), ("hold","hold__ws"), ("hold_count","hold_vio__count")]:
    value = m["timing__" + key]
    print(field, value)
    if value != pre[field]:
        sys.exit("Changed pre-edit timing")
PYTHON
```

The first invocation ends at 40. The second starts at 41 and originally ran through 60, including the failing pre-edit timing check. The repair consumes views through 47. Retain steps 05, 12, 30, 45 and 46. Do not use the earlier discarded floorplan.

## Apply the 19 changes and repeat extraction

```bash
repair prepare
"${cad[@]}" -v "$E:$E" -w "$E" -e HOME=/tmp "$IMAGE" \
    openroad -no_init -no_splash -exit -threads 4 add.tcl > "$E/add.log" 2>&1
repair resume
lane "$E"
repair check
```

The driver checks 34,476 retained placements and recovers both original netlists. It resumes at step 47 with the four edited views in the state from step 46. Stop on drift. Starting from another ODB or changing branch names requires a new repair.

The recipe uses `--fresh` for two differences between the archived run and a new reconstruction.

- **Runtime.** The state comparison ignores only 14 elapsed-time values. The actual states retain their measured durations.
- **Generated Liberty files.** In our fresh run, the generator chose a different default capacitance index. Each of the 288 tables per corner specifies its own index. The driver requires all 288 overrides and the default must be one of the three explicit vectors. After restoring the original default in memory, the driver requires the entire file to match the archived hash.

This comparison applies to the three generated output libraries only. No timing input library is changed. All other metrics and design checks still apply.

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

## Export and compare

```bash
handoff export "$E" "$X"
lane "$X"
F="$X/$RUN/final"
cmp "$F/lef/$T.lef" "physical/$T.lef"
cmp "$F/nl/$T.nl.v" physical/gates.v
python3 -IB "$H/compare.py" "$F/gds/$T.gds" > "$X/comparison.json"
python3 -IB -c 'import json,sys; s=json.load(open(sys.argv[1])); print(s["status"]); sys.exit(s["status"] not in ("identical","dates_only"))' "$X/comparison.json"
python3 -IB "$H/handoff.py" signoff "$X" "$M" "$PDK_ROOT" --dates
```

The last command stages files and checks both streams, DEF, LEF and both netlists without launching Magic. Require `identical` or `dates_only`. The comparison tool reports other differences for diagnosis. A change in ordering alone also stops this recipe. The fresh stream differed only at the 24-byte date payloads of BGNLIB and BGNSTR records. All 595,617 elements, including duplicates, stayed identical and in order.

## Optional continuation past the reproduced checkpoint

The remaining steps describe the original qualification. We did not rerun them on the newly dated copy. Use the unmodified global settings above. The handoff is strict by default. The explicit `--dates` option requires identical record bytes outside those date fields and preserves the actual new stream. Never replace a release file with this result.

```bash
rc=0
lane "$M" || rc=$?
test "$rc" = 2
python3 -IB evidence/check_markers.py
```

The signoff handoff checks the exported GDS, LEF, DEF and both netlists before Magic. Inspect `$M/route.log` and compare with `evidence/flow-exits.json`. Continue only if the sole deferred error is 355,400 Magic markers wholly inside SRAM and the recorded exception applies. The marker script checks the archive. The next handoff separately requires identical new raw and XML reports and verifies the stage 66 transition. Preserve the failed run.

```bash
python3 -IB "$H/handoff.py" conditional "$M" "$C" "$PDK_ROOT" --dates
lane "$C"
F="$C/$RUN/final"
cmp "$F/gds/$T.gds" "$X/$RUN/final/gds/$T.gds"
cmp "$F/lef/$T.lef" "physical/$T.lef"
cmp "$F/nl/$T.nl.v" physical/gates.v
```

Only `ERROR_ON_MAGIC_DRC=false` changes for 67–76. Exit 0 still reports failed DRC. Netgen compares abstract DEF/LEF connectivity with powered Verilog. Verify post-fill VPWR and VGND connectivity, 392 supply rectangles against signal routes, antenna checks and zero routing violations independently. Keep the unfiltered failing result. Any changed design requires fresh acceptance, including gate checks.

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

This reproduces the local geometry manifest's five values. Require all ten names in `evidence/precheck.xml` once each without skips, errors or failures in `reports/results.xml`. Require zero items in the three `reports/drc_*.xml` databases and an active SRAM rule in the log.

The [SRAM master comparison](../../docs/physical.md#connectivity-and-precheck) was a separate check against the PDK. Each SRAM hierarchy in the exported GDS uses 27 layer/datatype pairs. Geometry appears on 22 pairs and the other five contain only text.
