# Reconstructing the layout inputs

The fixed layout is in `physical/tt_um_ianchan2_proto.gds` and its abstract is in `physical/tt_um_ianchan2_proto.lef`. The gate replay uses `physical/gates.v`. Their [hashes](../evidence/layout.json) bind the results to this export. No physical design tools are needed to read the guide.

## Rebuild the input directory

The [input list](../hardening/portability/flow-eco1/lock.json) identifies the eight RTL files, the IHP kit, the Tiny Tapeout support checkout, the timing libraries and the flow inputs. Point `PDK_ROOT` at the parent of `ihp-sg13cmos5l` and `TT_SUPPORT` at the root of the support checkout. Use the revisions in the input list. From the root of the project, run the [stager](../hardening/portability/audit.py) with Python 3.10 or newer.

```sh
python3 -IB hardening/portability/audit.py \
  hardening/portability/flow-eco1 . \
  "$PDK_ROOT/ihp-sg13cmos5l" "$TT_SUPPORT" \
  --stage hardening/portability/reconstructed
```

Use an empty destination. Omitting the last line verifies the inputs without writing the directory. The script derives two SRAM declarations from the kit and checks all 15 input files. Keep the PDK external. The power-grid plugin and stripe code adapt [Ken Pettit's implementation](https://github.com/kdp1965/ihp-um-janestreet-prism) to these memories. The power-grid Tcl credits LibreLane and Efabless.

## Why step 47 matters

The selected run used LibreLane 3.1.0 Classic with `src/config_merged.json`, tag `compare`, and the directory containing the plugin as the run root. Global routing ended at step 40. Our original route continued from the antenna checks through extraction and the voltage-drop estimate at step 60. The repair starts from the detailed route at step 47, using constraints from step 45. The step numbers describe this pinned flow only.

The [repair driver](../hardening/repair/repair.py) checks its inputs before preparing work for OpenROAD or LibreLane. It does not run either tool. Set `BEFORE` to the original run root with its inputs and full `src/runs/compare` tree and `EDIT` to a new sibling. Use absolute paths visible to the tools.

1. Run `python3 -IB hardening/repair/repair.py prepare "$BEFORE" "$EDIT" "$PDK_ROOT"`. Check the paths, image and command recorded in `prepare.json`. The OpenROAD edit uses those arguments inside the edit directory and saves its output in `add.log`.
2. After a successful edit run `python3 -IB hardening/repair/repair.py resume "$BEFORE" "$EDIT" "$PDK_ROOT"`. The driver checks the changed logical and powered netlists, DEF and ODB, then substitutes them into the state from step 46. Read `resume.json`. The external LibreLane run uses the arguments in `args`, one per line, with plugin discovery from the edit directory.
3. After a successful route run `python3 -IB hardening/repair/repair.py check "$BEFORE" "$EDIT" "$PDK_ROOT"`. A changed database can move the cells or rename a branch. In that case derive a new repair for the new layout. Repeat timing, geometry, supply and gate checks for any new export.

## Reproduction boundary

We verified the input reconstruction, then [rehearsed the edit handoffs](../hardening/repair/verified.json) on the saved route. The original hardening and qualification ran locally. A clean rebuild from this review folder through place, route, GDS export and precheck remains untested. The [physical results](physical.md) apply to the exact files above.

## What runs on GitHub

The [layout workflow](../.github/workflows/gds.yml) packages the checked-in GDS, LEF and gate netlist through Tiny Tapeout’s pinned `custom_gds` action. It runs the stock precheck, compares the three downloaded hashes, checks the recorded commit and requires all ten cases. This tests the export. It skips synthesis and routing.

The [other workflow](../.github/workflows/verify.yml) checks a clean checkout and replays saved simulations. Both workflows take an explicit revision. Neither submits a design.
