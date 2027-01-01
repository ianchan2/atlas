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

The standard RTL flow cannot reconstruct this release from the eight sources alone. It expects a stock configuration and automatic sequence. Here the merged configuration uses a different source order, a custom power-grid step and an explicit stop and edit at step 47. The template simulation also expects a different testbench.

The [saved replay workflow](../.github/workflows/verify.yml) checks a clean checkout and replays saved simulations. The layout and saved replay workflows take an explicit revision. Neither submits a design.

## Hosted rebuild result

For later revisions, open the [rebuild runs on main](https://github.com/ianchan2/jane-street-asic/actions/workflows/atlas-rebuild.yml?query=branch%3Amain). Check the commit and all three job results for the revision you are reviewing. The measurements below belong to `f019a125`.

All three jobs in [run 53062527473](https://github.com/ianchan2/jane-street-asic/actions/runs/53062527473) passed for [commit f019a125](https://github.com/ianchan2/jane-street-asic/commit/f019a1251a24068ae9058c37324567c0ce9a3913). The [receipt](../evidence/hosted.json) records that revision’s measurements and SHA-256 digests.

The [ARM64 route](https://github.com/ianchan2/jane-street-asic/actions/runs/53062527473/job/164310704553) started from eight RTL files and the pinned Tiny Tapeout inputs. The step 47 repair inserted 19 cells and retained all 34,476 prior placements. The new LEF and gate netlist matched exactly. Replacing just the 24-byte date fields in one GDS library record and 326 structure records reproduced the hosted GDS byte for byte.

All [six 90 MHz reports](physical.md#at-90-mhz) matched their recorded hashes. Minimum setup and hold slack were +0.240179 ns and +0.033536 ns. Both rails connected after stripe extension. With assumed sources, worst nominal drops were 575 µV on VPWR and 396 µV on VGND.

**Magic DRC still failed.** The stock run exited 2. Two independent checks placed all 355,400 raw markers strictly inside seven SRAMs, the exception described in the [SRAM guidance](https://blog.janestreet.com/protocol-emulator-asic-competition/#faq). The conditional continuation exited 0 and retained the failure. Netgen matched DEF/LEF extraction against powered Verilog using SRAM stubs. This comparison does not cover the transistors inside the memories.

The [Tiny Tapeout precheck](https://github.com/ianchan2/jane-street-asic/actions/runs/53062527473/job/164367012819) passed all ten tests on the new package. The [zero-delay gate replay](https://github.com/ianchan2/jane-street-asic/actions/runs/53062527473/job/164367012796) matched 622,838 pin samples and both decoded results. The [routed turnaround tests](../timed/README.md#bus-turnaround) are separate local experiments.

## Audit the separate ARM rebuild

The [ARM64 workflow](../.github/workflows/atlas-rebuild.yml) runs only by manual dispatch on the public repository’s `main` branch. Supply its full reviewed commit SHA as `revision`. Check that all three jobs ran. A mismatched revision skips the route. Pushes do not start a rebuild. It has read-only repository permissions. It cannot submit a design.

Before routing, the [pinned simulator](../ci/hosted/simulator.sh) runs the first 28 clocks of the mixed capture on the reference gates. At tick 12 the wrapper releases reset and exposes a flip-flop on UO0. The [observer](../ci/hosted/observe.sv) prints the clock, data and reset at its ports and at the internal inputs used by the cell model. The original bench still rejects unknown outputs.

1. Check the commit and tree against `commit-tree.txt` in `atlas-evidence`. Match `release.sha256` to the checkout's `SHA256SUMS`, then run `python3 -IB ci/verify.py` there. The image digest, PDK and 15 staged input hashes are in `lock.json` and `inputs.json`. Run `sha256sum -c SHA256SUMS` inside the unpacked evidence directory. These are integrity checks. They do not authenticate a separate signer.
2. In `timing.json`, look for the original failure before the edit and six positive slack pairs afterwards. Compare each raw report digest to [the pinned six](../hardening/repair/reports.sha256). `stream.json` compares the new GDS with the release, allowing only dates to differ.
3. Read `stock.json` before `conditional.json`. Both retain **355,400 Magic errors**. The [containment and LVS tests](../ci/hosted/QUALIFY.md) require the original failure and check which abstract devices Netgen compared.
4. Check `readings.json` and `psm.log` after the SRAM stripe extension. Both rails must be connected. At step 60, [the rail check](../ci/rails.py) requires 81,979 ordinary terminals per rail, 14 SRAM power pins and seven SRAM ground pins. Compare `rails.json` with `irdrop.rpt` and `or_metrics_out.json`. The local reconstruction gave worst modeled drops of 575 µV on VPWR and 396 µV on VGND with assumed sources.
5. Compare `package.json` with the fresh GDS, LEF and Verilog in `tt_submission`. The Tiny Tapeout job requires all ten tests and three empty KLayout databases. A separate gate job verifies the same package and compiles its netlist. Check `atlas-gates/gates.json` for all 360,000 mixed and 262,838 arbitration samples. The two independent decoders and both full pin streams must match the stored functional results.

The package and the two evidence archives have one-day retention. The official precheck manages its own report archive. A failed run can leave partial evidence. Check all three job results before accepting a build.
