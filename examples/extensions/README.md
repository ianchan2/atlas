# Post-freeze pin experiments

Run from the repository root with Python 3.10 or newer. The saved replay uses the standard library and no simulator.

    python3 -IB examples/extensions/run.py ibus

Names are listed by `--help`. A saved replay recompiles the assembly, regenerates the host schedule, checks the input hashes and both recorded output digests, unpacks the actual gate capture and reruns its checker. Each capture is one sample per full clock in hexadecimal UO, UIO enable, UIO data order. A fresh run uses the local IHP models referenced by [the freeze profile](profile.json) and Icarus Verilog.

    python3 -IB examples/extensions/run.py ibus --model both \
        --kit "$PDK_ROOT/ihp-sg13cmos5l/libs.ref" --bin "$ICARUS_BIN" --out fresh-ibus

Set PDK_ROOT to the directory containing ihp-sg13cmos5l and ICARUS_BIN to the directory containing iverilog and vvp. Use a new result directory. Omit `--bin` if Icarus and vvp share a directory on PATH. Use `--model rtl` for RTL only. Each run saves the regenerated input files, compiled model logs, traces, independent decisions and receipt. To check an individual capture, run the case script in the same fresh checkout.

    python3 -IB examples/extensions/ibus/case.py check fresh-ibus/input fresh-ibus/gate/out.hex

The receipt includes the netlist SHA256 and separate full-trace hashes. Replays check both the successful replies and refusals. Pin predictions, fresh simulations and software-only sweeps are different kinds of evidence. All simulations here use zero-delay digital models. They give no measured board frequency, external timing margin or PHY qualification.

The [experiment index](../../docs/protocols.md) lists all 20 programs. Check the entire set with `python3 -IB ci/verify.py --replay` in a clean checkout. The runner checks ordinary host reply prefixes on UO0 as well as clocks, capture digests and case decisions.

## Original eight programs

| Folder | Clocks per model | Role exercised |
|---|---:|---|
| [mixed](mixed/README.md) | 360,000 | Six simultaneous pin transitions, one damaged UART input and a live program replacement. |
| [arbitration](arbitration/README.md) | 262,838 | Classical CAN on a synthetic wired-dominant pad. Yield to a winning ID and ACK only a valid frame. |
| [ibus](ibus/README.md) | 2,176,920 | Independently chosen FlySky iBus temperature sensor. Check the original conditions, predictions, simultaneous peer and negative messages. |
| [usb_control](usb_control/README.md) | 450,798 | Fixed GET_DESCRIPTOR exchange through setup, data, handshake and status, returning the first eight bytes. |
| [usb_ls](usb_ls/README.md) | 313,868 | Low-speed one-byte interrupt OUT target with on-chip packet checking and ACK. |
| [ethernet10](ethernet10/README.md) | 473,268 | 10 Mbit/s synchronous serial Ethernet-side ARP request and response for an address family. External PHY required. |
| [i2c_target](i2c_target/README.md) | 294,488 | One-byte I²C target register with state across requests at two nominal bus speeds. |
| [spi_target](spi_target/README.md) | 231,846 | SPI register target with four firmware-selected modes and separate return pin. |

Every example uses the same frozen wrapper, assembler and host tools. The new source is software only. AI agents wrote the programs, independent monitors and tests. The blind experiment discloses the assignment boundary and timings separately. The scripts require assertions enabled and fail on an unexpected input, missing trace, driver conflict or mismatched result.

## Reading the evidence

The eight traces contain 4,564,026 clocks per model, including boot, peer activity and result checks. The initial mixed run missed the expected MDIO edge at tick 212857. Removing one redundant delay on F corrected that edge with the same observer and peer schedule. The I²C target needed a firmware correction at ACK turnaround and a checker repair. Its [notes](i2c_target/README.md) describe both. The [blind assignment](ibus/README.md) retains its original program, first inputs and predictions.

Run the following from the root to verify the original group, including the original decisions and paired simulation logs.

    shasum -a 256 -c examples/extensions/SHA256SUMS
