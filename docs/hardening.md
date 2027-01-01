# Reconstructing the layout inputs

The fixed layout is in `physical/tt_um_ianchan2_proto.gds` and its abstract is in `physical/tt_um_ianchan2_proto.lef`. The gate replay uses `physical/gates.v`. Their [hashes](../evidence/layout.json) bind the results to this export. No physical design tools are needed to read the guide.

The [step-by-step recipe](../hardening/repair/REBUILD.md) goes from a clean source tree to a routed block, applies the edit, reruns extraction and compares six timing cases. Use a disposable copy. Keep the release checkout clean so the manifest check remains meaningful.

## Rebuild the input directory

The [input list](../hardening/portability/flow-eco1/lock.json) identifies the eight RTL files, the IHP kit, the Tiny Tapeout support checkout, the timing libraries and the flow inputs. Point `PDK_ROOT` at the parent of `ihp-sg13cmos5l` and `TT_SUPPORT` at the root of the support checkout. Use the revisions in the input list. From the root of the project, run the [stager](../hardening/portability/audit.py) with Python 3.10 or newer.

```sh
python3 -IB hardening/portability/audit.py \
  hardening/portability/flow-eco1 . \
  "$PDK_ROOT/ihp-sg13cmos5l" "$TT_SUPPORT" \
  --stage hardening/portability/reconstructed
```

Choose a new directory that does not exist. Omitting the last line verifies the inputs without writing the directory. The script derives two SRAM declarations from the kit and checks all 15 input files. Keep the PDK external. The two [power-grid adapters](credits.md) carry change notices. Staging verifies the notices and recovers the exact original run files for the layout tools.

## Why step 47 matters

The selected run used LibreLane 3.1.0 Classic with `src/config_merged.json`, tag `compare`, and the directory containing the plugin as the run root. Global routing ended at step 40. Our original route continued from the antenna checks through extraction and the voltage-drop estimate at step 60. The repair starts from the detailed route at step 47, using constraints from step 45. The step numbers describe this pinned flow only.

The [repair driver](../hardening/repair/repair.py) checks the incoming database and constraints before the [19 changes](physical.md#a-route-that-missed-timing). It verifies the retained placements and reverses the edits in memory to recover both original netlists. Detailed routing then resumes at step 47 with the edited OpenROAD database, DEF and two netlists.

The default comparison requires the recorded state fingerprints. For a new run, `--fresh` ignores 14 elapsed-time fields when comparing states. It also allows a different unused default capacitance index in each of the three generated Liberty files. All 864 lookup tables supply their own indexes. The driver checks every explicit index and value, and the routed database must match byte for byte.

## What reproduced

A [clean rebuild](../evidence/rebuild.json) took about 53 minutes on one six-CPU Linux arm64 guest. It stopped after export at step 65.

- **Timing.** The first route reproduced the −151 ps setup and −39 ps hold misses. After the 19 insertions, all 34,476 existing placements were unchanged and all six [timing reports](../hardening/repair/reports.sha256) matched byte for byte.
- **Netlists and layout.** The logical and powered netlists, DEF and LEF matched exactly. The GDS writer stamped a new date on the library and 326 structures. The [stream comparison](../hardening/repair/compare.py) matched every other byte, including the order of all 595,617 elements.

The release keeps the original export. [Magic, abstract LVS and the stock precheck](physical.md#checking-the-memories) ran on those files. The local rebuild did not repeat these checks on the newly dated copy.

## What runs on GitHub

The [layout workflow](../.github/workflows/gds.yml) packages the checked-in GDS, LEF and gate netlist through Tiny Tapeout’s pinned `custom_gds` action. It runs the stock precheck, compares the three downloaded hashes, checks the recorded commit and requires all ten cases. This tests the export. It skips synthesis and routing.

The standard RTL flow cannot reconstruct this release from the eight sources alone. It expects a stock configuration and automatic sequence. Here the merged configuration uses a different source order, a custom power-grid step and an explicit stop and edit at step 47. The template simulation also expects a different testbench. The custom export is a technical choice. A precheck result alone does not establish competition eligibility.

The [other workflow](../.github/workflows/verify.yml) checks a clean checkout and replays saved simulations. Both workflows take an explicit revision. Neither submits a design.
