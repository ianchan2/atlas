# Fitting the memories

A lane can fetch its next word while the host writes a different lane's memory. Each lane has a 512 × 16 SRAM with room for two programs. A separate 64 × 16 memory records events. All seven need connections to the same supply grid.

![Program memories and shared trace on the routed floorplan](die.svg)

The map comes from the [placed cells](../evidence/placement.json) in an 8 × 4 IHP SG13CMOS5L Tiny Tapeout block. Memories occupy 23.76% of the core. The other cells, excluding spacers, occupy 42.34%. The total is 66.10%.

Why leave a third of the core free? Consider the region above B. The first layout put a clock buffer in a narrow strip behind the memory. Its escape wire crossed a supply shape. We discouraged placement in the strip and the number of cells there fell from 99 to 37. Across the chip, some regions already use more than three quarters of their available standard cell sites. A global utilization number hides that difference.

## A route that missed timing

We used LibreLane, OpenROAD and OpenSTA. After moving the cells, the router finished with no reported design rule violations. The setup slack was still −151 ps. A data path arrived too late. Thirteen input paths had the opposite problem. The worst hold slack was −39 ps.

We delayed the thirteen inputs, buffered five SRAM branches with slow transitions and split a load on the late path. That changed 19 cells. We checked which endpoints each change affected, routed the result again and extracted the wire delays.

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

The Metal4 supply extensions follow [Ken Pettit's SRAM walkthrough](https://kdp1965.github.io/ihp-um-janestreet-prism/ihp_sram_macro.html). The power-grid adapter builds on [PRISM](https://github.com/kdp1965/ihp-um-janestreet-prism). We checked both supply nets for connectivity and checked signal metal against all 392 SRAM supply rectangles after routing and fill. The voltage drops in the timing record use the tool's assumed sources. They are estimates, with no measured current or package model.

[LibreLane exited 2](../evidence/flow-exits.json) after stages 66–76. Its only deferred error was 355,400 Magic DRC markers. Two independent checks placed every raw marker strictly inside one of seven SRAMs, at least 40 nm from its edge. The XML omitted 138 contact markers. Run `python3 evidence/check_markers.py` to reconstruct the raw report, verify its digest and repeat the containment check against the recorded placements. Under the [competition’s SRAM exception](https://blog.janestreet.com/protocol-emulator-asic-competition/), we reused stage 66 and repeated stages 67–76 with only `ERROR_ON_MAGIC_DRC=false`. That run exited 0 and still reported **DRC failed**. Netgen matched the DEF/LEF extraction to powered Verilog with abstract cells and SRAMs. This checks connectivity without comparing transistors. Both LibreLane runs skipped the KLayout DRC checker. The separate Tiny Tapeout precheck ran KLayout.

The stock Tiny Tapeout precheck ran on the exported layout. [All ten checks](../evidence/precheck.xml) passed, with three empty KLayout reports. Both memory masters match the PDK across 27 polygon layers, including the SRAM marker layer. The [precheck record](../evidence/precheck.json) identifies the exact GDS. See the [check summary](../evidence/checks.json) and the separate [pin tests](verification.md).

[Reconstruct the flow inputs](hardening.md) · [Verification](verification.md)
