# Replaying the chip

Run from the repository root with the [pinned tools](../docs/verification.md). All cocotb tests enter through the Tiny Tapeout pins. The bench drives during the low clock phase and checks settled outputs at the falling edge. The nominal 60 MHz simulation clock has a 16,666 ps period. Timing tables use whole ticks.

| Command | Coverage |
|---|---|
| `make stock` | Fast smoke. Assemble the three programs, compare them with hand-written words, load them over the wire and run them together. Includes the in-place SPI speed switch. |
| `make test` | All nine cases below with seed 20270118. The root runner also checks the XML for missing cases. |
| `make concurrency` | One RTL boot and [24 successive schedules](concurrency.py). Independently decode MOSI, UART TX and the resolved I²C bus. |
| `make toolchain` | Program and image comparisons, label and operand checks, command encoding, replies, stale cache and recovery decisions. |
| `make unit` | Test engine, loader, queue and compare all 65,536 hardware decoder outcomes against software. |
| `make formal` | Run the SymbiYosys proofs and witness checks described in [verification](../docs/verification.md). |
| `make check` | Lint, unit, toolchain, formal, pin tests, concurrency sweep and generic Yosys synthesis. |
| `make mapped-test LIBERTY=/path/to/typ.lib` | Rebuild the pre-route CMOS5L map and run the pin tests in Verilator with Liberty-derived functions. |
| `make gate` | Use the same pin suite on a fresh unpowered IHP netlist with actual PDK cell models. Requires a local GDS build and `PDK_ROOT`. |

## Where to start debugging

| File | Failure it can expose |
|---|---|
| [test.py](test.py) | Concurrent SPI, UART TX and I²C activity. Early visibility of an eight-byte result, or SPI retiming after entry. |
| [compare.py](compare.py) | Partial reset, wrong final complement despite GO, parity error, probe, NACK, stuck SCL, post-NEXT trap and loss of enable while driving. |
| [spi_modes.py](spi_modes.py) | Wrong SPI controller phase, polarity, delayed input age or misplaced CS around one-byte transfers. |
| [i2c_rates.py](i2c_rates.py) | Wrong SCL width, ACK or gap between queued writes. Guards are program delays. |
| [uart_rx.py](uart_rx.py) | Incorrect byte, stop level or timeout at 115,200 or 9,600 baud. One armed byte per job. |
| [feedback.py](feedback.py) | Sampling a lane's own output one clock too early, or accepting a stale level as an edge. |
| [delay_pins.py](delay_pins.py) | Config echo, independent rates, queued and busy rejection, reset and eight-byte watchdog boundary. |
| [reaction.py](reaction.py) | Three simultaneous inputs, independent open-drain release, lost setting receipt and an even-parity two-bit error. |
| [receipts.py](receipts.py) | Lost receipt of a successful SPI request. Recover via the same-session probe and pop exactly one byte. |

The [hand schedules](m2_examples.py) predict observable transitions independently of instruction decode. The [wire harness](m2_pins.py) checks the board pins on every tick and never seeds internal registers. Its ideal bidirectional peers only pull low. Push-pull mode is checked at engine level. Inspect `test/results.xml` and `test/tb.fst` before a rerun. Use `cd test && gtkwave tb.fst tb.gtkw` for the RTL waveform. Preserve the input bytes, clock, raw pin changes and expected and observed edges for any mismatch.
