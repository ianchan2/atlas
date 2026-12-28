# Reaching 60 MHz on three lanes

The first route missed setup on 25 paths, all from the loader's `live` register. The control signal was selecting between the loader address and each engine's program counter. Enabling post-global-route timing and capacitance repair alone made the result slightly worse. The estimates missed the final wire delay.

| Local revision | Slow setup | Worst hold | Failed setup paths | Core utilization |
|---|---:|---:|---:|---:|
| eaaf1ad, original A636 | −0.886 ns | +0.112 ns | 25 | 42.98% |
| 2a104ad, extra routing repair | −1.022 ns | +0.111 ns | 30 | 42.98% |
| a840e4b, read address and stronger buffers | +0.246 ns | +0.100 ns | 0 | 42.59% |

## Removing the late select

On the third branch, based on eaaf1ad, each bank now uses `pc | addr[5:0]`. While loading, the parked engine holds its PC at zero. Verification finishes at header FE. The link masks the header to zero on the address bus and stays there during execution. Only one of these addresses can contribute nonzero bits. This preserves the original fetch cycle and all encodings. A future loader that keeps a nonzero address while live would invalidate the change.

Run `test/address/replay.sh` with Icarus, Python, Yosys, SymbiYosys and Z3 on PATH. K-induction checked the two-state address invariant and old versus new selectors for all three banks with one initial clear clock and arbitrary later inputs. The testbench interrupts loading, verifies all 192 program addresses, reaches PC 63 on all three lanes, and disables the design. A deliberate failure shows why using the **raw** FE counter would fetch word 62 when the correct address is 0. This proof concerns sampled addresses only.

The same physical trial excluded the weakest general buffer and selected the two-unit synthesis buffer. The measured result includes both changes. Their separate contributions to slack are unknown.

## What was measured

Local Linux ARM64 LibreLane 3.1.0, IHP CMOS5L e73adb4, Tiny Tapeout tools 18d83711, 8×4, Metal4. Clock 16.666 ns, uncertainty 0.25 ns, generic input and output timing budget of 20% of the period. The extracted netlist of a840e4b uses 28,732 cells and 514,587 µm² before fillers. The core fits three lanes. Utilization alone cannot establish that a fourth will route.

| Cell corner with nominal extracted wiring | Worst setup | Worst hold |
|---|---:|---:|
| Slow, 1.08 V, 125 °C | +0.246 ns | +0.630 ns |
| Typical, 1.20 V, 25 °C | +6.265 ns | +0.298 ns |
| Fast, 1.32 V, −40 °C | +7.888 ns | +0.100 ns |

Zero setup and hold violations or negative totals. Magic DRC, antenna and netlist LVS passed. All ten entries in the pinned TT precheck passed locally, including the CMOS5L deck. Precheck ran with macOS ARM64 Python and container KLayout 0.30.14. The three input files matched the final package byte for byte. All nine functional pin cases passed with the packaged gate netlist and PDK models in Icarus, seed 20270118. No SDF or external board measurement. No hosted workflow was run.

**Open electrical issues.** Two C-bank wires exceeded the slow transition limit at four pins, with 2.856 ns worst versus 2.5074 ns allowed. One lies on the worst setup path. There were also 24 fanout violations per corner and zero capacitance violations. These are warnings in the pinned flow. Review the wire lengths, loading and cell drive before release. The default power-source model limits the IR-drop result. Async input behavior, pad and mux delays, external rise times and actual bus recovery need separate checks.

## Local package identifiers

* GDS SHA-256 `73c643db847f5b3ffa0dc3281bdbce4f710aadeaec64e2c9a910e57792a1e283`
* Verilog SHA-256 `1e90b292e5419b3a9bc5beee3d9628c355bcd1c5f761617b0ef6afc5fb57e06f`

The implementation remains subject to review. A release requires fresh evidence for the exact submitted revision.
