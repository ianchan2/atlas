# Replaying the protocol experiments

Run from the repository root with Python 3.10 or newer. The saved replay uses the standard library and no simulator.

    python3 -IB examples/extensions/run.py ibus

Use `--help` to list the experiments. A replay assembles the program, regenerates the host schedule, verifies the input hashes and both output digests, then runs the checker on the saved gate capture. Each sample contains three hexadecimal bytes per clock in the order UO, UIO enable, UIO data.

## Fresh simulations

Use Icarus Verilog and the pinned IHP models in the [simulation profile](profile.json). Set `PDK_ROOT` to the directory containing `ihp-sg13cmos5l`. Put `iverilog` and `vvp` on your path, or pass their directory to the runner with `--bin`. Run the commands from the repository root in one shell.

```sh
export KIT="$PDK_ROOT/ihp-sg13cmos5l/libs.ref"
work=$(mktemp -d)
python3 -IB examples/extensions/run.py ibus --model both --kit "$KIT" --out "$work/ibus"
python3 -IB examples/extensions/ibus/case.py check "$work/ibus/input" "$work/ibus/gate/out.hex"
```

Use a fresh output directory outside the checkout for each run. The inventory check rejects extra files. The runner saves the stimuli, compiler logs, pin captures, decoded results and receipt. The last command above checks the new gate capture separately. Use `--model rtl` to run RTL alone and read the trace from `rtl/out.hex`.

The [USB enumeration bench](usb_enum/pins.sv) adds digital jumpers between pins. Other cases use the original wrapper bench. The receipt includes the SHA-256 digest of the netlist and a digest for each complete trace. The checker verifies both valid replies and cases where the device must remain silent. The simulations use zero-delay digital models. They cannot establish board frequency, external timing margins or PHY conformance.

The [experiment index](../../docs/protocols.md) lists all 22 programs. Check the entire set with `python3 -IB ci/verify.py --replay` in a clean checkout. The runner checks ordinary host reply prefixes on UO0 as well as clocks, capture digests and case decisions.

## Original eight programs

| Folder | Clocks per model | Role exercised |
|---|---:|---|
| [mixed](mixed/README.md) | 360,000 | Six simultaneous pin transitions, one damaged UART input and a live program replacement. |
| [arbitration](arbitration/README.md) | 262,838 | Classical CAN on a synthetic wired-dominant pad. Yield to a winning ID and ACK only a valid frame. |
| [ibus](ibus/README.md) | 2,176,920 | FlySky iBus temperature sensor. Compare the predicted replies and rejection cases with and without concurrent UART traffic. |
| [usb_control](usb_control/README.md) | 450,798 | Fixed GET_DESCRIPTOR exchange through setup, data, handshake and status, returning the first eight bytes. |
| [usb_ls](usb_ls/README.md) | 313,868 | Low-speed one-byte interrupt OUT target with on-chip packet checking and ACK. |
| [ethernet10](ethernet10/README.md) | 473,268 | 10 Mbit/s synchronous serial Ethernet-side ARP request and response for an address family. External PHY required. |
| [i2c_target](i2c_target/README.md) | 294,488 | One-byte I²C target register with state across requests at two nominal bus speeds. |
| [spi_target](spi_target/README.md) | 231,846 | SPI register target with four firmware-selected modes and separate return pin. |

These examples use the same hardware, assembler and host tools. Run the scripts with assertions enabled. They reject unexpected inputs, missing traces, conflicting drivers and incorrect replies. The [trial records](../../docs/protocols.md#programming-trial-records) list the inputs available during programming and the time spent on each task.

## Reading the evidence

The eight traces cover 4,564,026 clocks per model, including boot, peer activity and result checks. The first mixed run missed an MDIO edge at tick 212857. Removing one redundant delay on F corrected the edge with the observer and peer schedule unchanged. The [I²C target](i2c_target/README.md) required changes to both the firmware and the checker. The [iBus record](ibus/README.md) preserves the first program, inputs and predictions.

To verify the files for the original eight programs, including the simulation logs, run the following from the project root.

    shasum -a 256 -c examples/extensions/SHA256SUMS
