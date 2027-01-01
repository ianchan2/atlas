# Fitting the memories

A lane can fetch its next word while the host writes a different lane's memory. Each lane has a 512 × 16 SRAM with room for two programs. A separate 64 × 16 memory records events. All seven need connections to the same supply grid.

![Program memories and shared trace on the routed floorplan](die.svg)

The map comes from the [placed cells](../evidence/placement.json) in an 8 × 4 IHP SG13CMOS5L Tiny Tapeout block. Memories occupy 23.76% of the core. The other cells, excluding spacers, occupy 42.34%. The total is 66.10%.

The average hides a problem above lane B. The first layout put a clock buffer in a narrow strip behind the SRAM. The wire leaving the buffer crossed a supply shape. Discouraging placement in that strip reduced the cell count there from 99 to 37. Elsewhere, some regions already used more than three quarters of their available standard cell sites.

## A route that missed timing

I used LibreLane, OpenROAD and OpenSTA for physical design. After the placement change, the router reported zero violations. I wanted to close timing without moving any of the existing cells.

One data path needed less delay to meet setup. Thirteen input paths needed more delay to meet hold. The repair split the load on the late path, added a delay cell to each of the thirteen inputs and buffered five SRAM branches with slow transitions on C and F.

| At 90 MHz | Before repair | After repair |
|---|---:|---:|
| Worst setup slack | −151 ps | +240 ps |
| Worst hold slack | −39 ps | +34 ps |
| Cells added by the repair | 0 | 19 |
| Original placements retained | 34,476 | 34,476 |

The [repair driver](../hardening/repair/repair.py) checks every original placement. It then undoes the edits in memory and compares both the logical and powered netlists byte for byte with the originals.

The pre-repair slack comes from the [original route](../evidence/rebuild.json). The final margins are the smallest across [six timing checks](#at-90-mhz) after rerouting and extracting wire delays. A [clean rebuild](hardening.md#what-reproduced) reproduced the original misses and all six final reports.

## Follow a memory into the layout

In [Interactive → Layout](../Atlas.html#placement), select **B**, zoom in and switch from **Map** to **Blend**. The labels stay put. Choose **GDS** to see the original raster without the lane colors. One pixel represents about 0.10 µm. Extra zoom enlarges the pixels.

The raster comes from the [Tiny Tapeout action](https://github.com/ianchan2/jane-street-asic/actions/runs/52927505074) on the same GDS. The viewer loads the 17,242 × 7,106 image only on request. Use the GDS itself in KLayout to inspect a layer or measure a spacing. The colored placement map and selected wire centerlines explain function. They cannot establish geometry or timing.

## At 90 MHz

Each pair below is the least setup and hold slack in nanoseconds. The first budget reserves 20% of the period on each interface. The second keeps a longer absolute delay on the inputs and outputs. Both use 250 ps clock uncertainty, early and late derates of 0.95 and 1.05, and nominal interconnect extraction.

| Cell corner | [2.222 ns I/O](../physical/main90.sdc) | [2.857 ns I/O](../physical/fixed90.sdc) |
|---|---|---|
| Slow, 1.08 V, 125 °C | +0.240 / +0.204 | +0.240 / +0.460 |
| Typical, 1.20 V, 25 °C | +3.597 / +0.199 | +2.327 / +0.199 |
| Fast, 1.32 V, −40 °C | +4.597 / +0.034 | +3.327 / +0.034 |

The temperatures in the table describe the standard cells. In the fast corner, both SRAM timing libraries use −55 °C. The [library selection](../hardening/portability/flow-eco1/src/config_merged.json) records the mixed corner.

The [timing record](../evidence/layout.json) ties 34,585 extracted nets and 102,091 connections to this layout. The six checks have zero slew, fanout and capacitance violations. They cover the block. An external clock, chip multiplexer, pads, board and peripheral all have their own requirements. The [competition FAQ](https://blog.janestreet.com/protocol-emulator-asic-competition/) discusses a 60 MHz board clock. Programs for another clock need a suitable source or timing changes.

## Checking the memories

The Metal4 supply extensions follow [Ken Pettit's SRAM walkthrough](https://kdp1965.github.io/ihp-um-janestreet-prism/ihp_sram_macro.html). The power-grid adapter builds on [PRISM](https://github.com/kdp1965/ihp-um-janestreet-prism). After routing and fill, both supply nets were connected. A check of all 392 SRAM supply rectangles found no overlap with signal metal. The voltage drops in the timing record are estimates based on assumed sources, without measured current or a package model.

### Magic DRC

Magic reported **355,400 markers**. Two independent checks placed every raw marker inside one of the seven SRAMs, at least 40 nm from its edge. The [XML report omitted 138 contact markers](../evidence/markers.json), so the containment check uses the raw report. Run `python3 -IB evidence/check_markers.py` to reconstruct it, verify its digest and repeat the check against the recorded placements.

Magic DRC was the only deferred error when [LibreLane exited 2](../evidence/flow-exits.json) after stages 66–76. Under the [competition’s SRAM exception](https://blog.janestreet.com/protocol-emulator-asic-competition/), we reused stage 66 and repeated stages 67–76 with only `ERROR_ON_MAGIC_DRC=false` changed. LibreLane exited 0 and still reported **DRC failed**.

### Connectivity and precheck

Netgen matched the DEF/LEF extraction to powered Verilog using abstract cells and SRAMs. This checks connectivity without comparing transistors.

Both LibreLane runs skipped KLayout DRC. The separate stock Tiny Tapeout precheck ran KLayout on the [original export](../evidence/precheck.json). [All ten checks](../evidence/precheck.xml) passed and all three KLayout reports were empty.

A comparison outside the precheck matched both SRAM masters to the PDK, including the SRAM marker layer. Each master uses 27 layer/datatype pairs in the GDS. Of these, 22 contain geometry and five contain only text. See the [check summary](../evidence/checks.json) and the separate [pin tests](verification.md).

[Reconstruct the flow inputs](hardening.md) · [Verification](verification.md)
