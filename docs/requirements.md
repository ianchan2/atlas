# Competition requirements and evidence

The [Jane Street rules and FAQ](https://blog.janestreet.com/protocol-emulator-asic-competition/) and [Tiny Tapeout competition brief](https://tinytapeout.com/competitions/jane-street-tt-protocol-emulator/) agree on the hardware and judging criteria. The organizer's FAQ gives the precise cutoff of **18 January 2027, 23:59 AoE** (19 January, 11:59 UTC or 05:59 Chicago). Around four designs are planned for the March shuttle, subject to foundry scheduling. One entry per team. The organizer says submission forms went out by email. An updates signup alone does not enter the competition.

## Release checklist

These are acceptance tests to run, with no passes implied.

| Requirement | Evidence to retain for the submitted revision |
| --- | --- |
| Public, open-source repository at submission. Private development is allowed. | Review all history, authorship, licenses and redistributable dependencies before approving publication. Retain the [template's Apache-2.0 license](https://github.com/TinyTapeout/ttihp-verilog-template/blob/main/LICENSE). Confirm the public link works from a clean checkout. |
| General-purpose hardware reprogrammable after fabrication | Include RTL, tests, architecture and instruction semantics, a documented loader, assembler or equivalent toolchain and runnable examples for every protocol claimed. Demonstrate a reload on unchanged hardware. |
| Tiny Tapeout GDS and precheck pass | Record commit, tool revisions, PDK, GDS artifact and precheck reports together. Verify each job separately. The organizers strongly recommend gate simulation and require no extra sign-off beyond their flow. |
| Verification write-up including AI use | Explain what AI produced, what people reviewed, independent checks, actual failures and residual gaps. Include commands, seeds and trace excerpts. A video is optional. |

## Judging priorities and our proposed tests

Judges give no numeric weights. **Flexibility comes first.** Architecture, demonstrated protocols, verification and a clear explanation of new techniques matter. The tests below are project choices.

- **Unseen protocol.** Freeze RTL, ISA, assembler and loader by commit before an independent challenger chooses a previously unplanned, benign protocol within the published timing and pin limits. Supply only programmer documentation and tools. Archive the challenge, program, expected waveform and negative case. Replay the same bytes against the model, RTL and gate netlist. Report any mismatch or design change. A changed design needs a new challenge.
- **Baseline.** Use independent pin monitors for common UART rates and framing errors, SPI modes 0–3 with both clock edges checked, and I²C at 100 and 400 kHz with START, STOP, ACK, NACK and open-drain release. No mandatory line rate. Concurrent execution and both controller and target roles earn consideration. Compare edge timing under contention against standalone runs.
- **Stretch.** Defer low-speed USB and 10 Mbit/s Ethernet until timing, area and verification allow. Identify any off-chip physical interface and precisely which coding, CRC and clock recovery functions run on chip.

## Physical constraints

- Start from [Tiny Tapeout IHP Verilog `main`](https://github.com/TinyTapeout/ttihp-verilog-template) for IHP 130 nm CMOS5L. Set `project.tiles` to `"8x4"`. Smaller builds are permitted. The slot spans 32 tiles, about 1 mm² nominal. Roughly 1,000 cells per tile is an estimate. Check mapped area, clock-tree overhead, congestion and post-route setup and hold.
- Preserve the [exact top-level interface](https://tinytapeout.com/hdl/important/) with unique `tt_um_` name, eight inputs, eight outputs, eight bidirectional pins, active-high output enables, `ena`, `clk` and active-low `rst_n`. Test safe reset from unknown state and reload after deselection loses power. No analog pads. Document external pull-ups, level shifting or transceivers for 3.3 V board I/O. Tile supply is 1.2 V.
- The board supports 60 MHz. The [template configuration](https://github.com/TinyTapeout/ttihp-verilog-template/blob/main/src/config.json) starts at 20 ns (50 MHz). No contest clock target. Budget synchronizers and external delays separately. The estimated 10 ns pad/mux round trip and roughly 66 MHz output ceiling await silicon measurements. A custom SDC replaces all default internal timing constraints.
- [Local hardening](https://tinytapeout.com/guides/local-hardening/) must match the shuttle action's LibreLane and PDK. Use the IHP unpowered `nl` netlist for gate simulation. If a run exceeds GitHub's six-hour limit, use the official local flow and current `ttihp27a` custom GDS action with precheck.
- If using [IHP SRAM](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example), verify power stripe extension, matching LVS and fully connected VPWR/VGND in the IR-drop report. Keep LEF consistent with actual GDS. Never edit LEF alone to bypass a check.
