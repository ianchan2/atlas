# Programmable protocol emulator

The goal for the [Jane Street ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/) is to implement a new wire protocol after fabrication using only a programmer guide and host tools. This revision has **three programmable lanes in RTL**. The [blind test](GOAL.md) will put that goal to an independent author after a freeze.

## Follow a byte

The host loads all three programs through four pins. It then sends payload bytes and collects results. Each lane owns its program memory, instruction timing and pins. A slow peer stalls only its own lane. A program can change what it transmits based on a sampled bit without returning to the host.

```text
      STB / DIN / CS_n                    DOUT
             |                              ^
             v                              |
     +--- verified loader and shared host link ---+
     |                   |                        |
    A queue             B queue                 C queue
     |                   |                        |
    A engine            B engine                C engine
     |                   |                        |
    ui3–4               ui5–6                   ui7
    uo1–3               uo4–5                   uo6
    uio0–3              uio4–5                  uio6–7

   Inside one lane
   8-byte TX queue -> payload -> TX shift -> pin data and enables
                         |                       ^
   64 x 16 program -> PC, decoder, timer, loop, X |
                         ^                       |
   synchronized pins -> compare / capture -> RX shift -> 8 result slots
```

The [default image](tools/programs.py) runs eight bytes of SPI on A, one UART transmit byte on B and an I²C write on C. Set ui4 before an A job to choose the SPI rate. The same program supports both 1 MHz and 500 kHz at the 60 MHz design target. Every job must have all input bytes and room for every result before starting. HALT publishes its results together. A fault cannot undo wire activity.

The [A636 rate program](docs/decisions/004-programmed-delay.md) lets the host set a different delay for each lane between jobs. Three lanes can also [react to simultaneous inputs](test/reaction.py) and release their open-drain lines at different times.

## Try it

With the [local tools](docs/verification.md#reproduce-the-local-checks) on PATH, run from this directory.

```sh
python3 -B -m tools.programs    # list addresses, instruction words and source
make stock                      # quick boot and concurrent transfer
make check                      # lint, unit tests, tools, proofs, pin tests, synthesis
make docs                       # needs pinned TT support tools
```

- [Programmer guide](docs/programming.md) and [host reference](docs/host.md) describe the ISA, pin map, image, transactions and error handling.
- [Architecture decision](docs/decisions/003-three-lanes.md) follows one SPI byte clock by clock. [Pin assignments](info.yaml) give the physical connections.
- [Test guide](test/README.md) and [verification record](docs/verification.md) give commands and limits. The [local 8×4 layout](docs/decisions/005-physical.md) passed 60 MHz setup and hold, precheck and nine gate cases. Slew and fanout warnings remain.
- [Milestones](GOAL.md), [review workflow](AGENTS.md) and [requirements](docs/requirements.md) track release decisions. [Workflows](.github/workflows/) require manual dispatch.

## Provenance

We started from [Tiny Tapeout's IHP Verilog template](https://github.com/TinyTapeout/ttihp-verilog-template/tree/3b87b05b738e62103995470f655c4d218d6407fb) at `3b87b05b738e62103995470f655c4d218d6407fb` under [Apache-2.0](LICENSE). The template interface, fabrication configuration and workflow layout remain. Project-specific changes include the top module, 8×4 geometry, 60 MHz target, pinned manual workflows and the programmable design and tests. The original adder bring-up is preserved at `d527d66`.
