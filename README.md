# Programmable protocol emulator

Can someone implement a new wire protocol after the silicon is fixed, using only the programmer guide and host tools? That is the experiment behind this entry for the [Jane Street ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/).

**Current hardware is the bring-up adder.** It checks the Tiny Tapeout interface on an 8×4 IHP CMOS5L project. No protocol engine has been implemented. The [milestones](GOAL.md) define when that changes.

## Run the baseline

With the [toolchain set up](docs/verification.md#reproduce-the-local-checks), run from the repository root.

```sh
make stock       # original example, one test
make check       # lint, two RTL tests, formal, scheduling sweep
make docs        # separate pinned tt-support-tools checkout
```

The adder maps A and B to the low byte of A + B. [Pin assignments](info.yaml) and the [datasheet](docs/info.md) describe this revision only. [Results and limits](docs/verification.md) include a deliberately injected fault the example missed.

## Proposed experiment for review

```text
programs -> assembler + timing listing -> host -> halted loader + readback
                                                       |
                                      +----------------+----------------+
                                      v                                 v
                                32 x 16 store A                   32 x 16 store B
                                      |                                 |
pins -> input synchronizers ----> lane A                            lane B <--- synchronized pins
                                      |                                 |
                                      +------ fixed pin ownership ------+
                                                       |
                                          registered data and enables
                                                       v
                                                    I/O pins
```

Each lane would keep its own position and timing while its peer waits. Compare that with one engine alternating two fixed slots. Both candidates must run the same programs and use the same pin checks. The [decision record](docs/decisions/001-engines.md) quantifies the timing and storage tradeoffs. Review the [proposed interface](docs/decisions/002-review.md) before choosing an encoding or writing the controller.

## Repository map

- [GOAL.md](GOAL.md) tracks milestones and approvals. [Requirements](docs/requirements.md) separate judging criteria from our engineering targets.
- [AGENTS.md](AGENTS.md) defines task boundaries, test evidence and merge ownership.
- [src](src/) contains production RTL and the flow configuration. [test](test/) contains the bench, vectors and formal harness. [tools](tools/) contains the baseline model and timing study. The assembler and loader belong here in M1.
- [.github/workflows](.github/workflows/) contains manual test, documentation, FPGA and GDS jobs. No automatic runs or Pages deployment.

## Provenance

Imported the [Tiny Tapeout IHP Verilog template](https://github.com/TinyTapeout/ttihp-verilog-template/tree/3b87b05b738e62103995470f655c4d218d6407fb) from main at `3b87b05b738e62103995470f655c4d218d6407fb`. Kept the [Apache-2.0 license](LICENSE), stock arithmetic, test and physical configuration. Renamed the top, filled in metadata, added checks, pinned workflow inputs and omitted optional editor and container setup. This is an independent competition project.
