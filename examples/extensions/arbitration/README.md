# Lose arbitration, then acknowledge the winner

Queue byte `A5` for base identifier `403` (hex) on [lane A](A.asm). With an ordinary peer ACK, the host reads status `00`. Queue the same byte again and let a competing `402` win on the last identifier bit. Atlas releases the pad through the winning payload and CRC, then sinks the line for exactly one ACK bit. The host reads `02`. Change the winner's CRC and Atlas stays released, reporting `03`.

This is a **digital Classical CAN exercise** on one synthetic wire. Keep it in the simulator. No physical CAN interface or live network is involved.

## Reproduce

Run from the package root. The first command checks saved samples. The second compares new RTL and gate captures. Follow the [kit setup](../README.md#fresh-simulations) and choose a fresh output directory.

```sh
python3 -IB examples/extensions/run.py arbitration
python3 -IB examples/extensions/run.py arbitration --model both --kit "$KIT" --out "/tmp/atlas-arbitration"
```

One verified cold load serves nine jobs. Each job starts with one host PUSH. A low pulse on UI3 launches the frame. The host link stays idle during the bit stream, then a POP reads one status byte. Changing the peer stimulus changes the lane's decisions without changing the firmware or selecting a different entry page.

| Case | PUSH | Winner ID and data | First differing wire bit | Atlas action | POP |
|---|---|---|---|---|---|
| control | A5 | 403 A5 | — | Send frame and observe peer ACK | 00 |
| lost10 | A5 | 123 00 | 1 | Receive after losing at ID10, ACK | 02 |
| lost1 | A5 | 401 FF | 11 | Receive after losing at ID1, ACK | 02 |
| lost0 | A5 | 402 36 | 12 | Receive after losing at ID0, ACK | 02 |
| crc | A5 | 402 36 | 12 | Withhold ACK for incorrect CRC, stuffing recomputed | 03 |
| stuff | A5 | 402 36 | 12 | Withhold ACK for a sixth consecutive zero | 03 |
| delimiter | A5 | 402 36 | 12 | Withhold ACK for dominant CRC delimiter | 03 |
| no-ack | A5 | 403 A5 | — | Send six dominant error bits immediately after the empty ACK slot | 01 |
| fresh | 10 | 403 10 | — | Send new frame and observe peer ACK | 00 |

Identifiers, data and statuses are hexadecimal. Wire positions start at SOF = 0 and include stuff bits. The three malformed rows identify the intended message. The peer is a deterministic stimulus, so it keeps playing those malformed sequences without generating additional error flags.

## Read the pins

UIO0 starts in open-drain mode. Output data always stays zero. An asserted output enable means dominant, and release plus the fixture's pull-up means recessive unless the peer pulls low. The frozen [pin fixture](../../../test/pins.sv) rejects two simultaneous drivers, even if both would pull low. Atlas alone therefore supplies the identical prefix. The peer begins driving at the first differing identifier bit. After loss, Atlas may only drive a valid ACK. On its own transmit path, Atlas supplies all bits except the peer's ACK.

At 60 MHz, each bit lasts 120 clocks or 2 µs (500 kbit/s). The low UI3 pulse reaches WAIT after two clocks. The idle check and CALL put SOF six clocks after the pulse starts. A TAKE at bit offset 93 sees the UIO sample from offset 90, three clocks earlier, for a 75% sample point. In the `lost0` schedule SOF is tick 219028. The peer asserts dominance at 220468, Atlas samples at 220558, and its only later drive is the ACK at ticks 224548–224667 inclusive.

## Follow the program

The 242-word program fixes the 11-bit identifier and one-byte base header. It branches on every recessive identifier bit. Each loss path knows how many identifier bits remain. The decisive dominant bit of the competing identifier enters the same CRC state that already contains the common prefix. Atlas verifies RTR, IDE, r0 and DLC and checks the winning byte and CRC without returning that byte to the host. The POP reports the disposition only.

The low five receive bits track physical runs of either polarity. After five equal bits, the opposite symbol starts the next run and stays outside the CRC. With this fixed identifier none of the three arbitration decisions can itself complete a five-bit run. The CRC-15/CAN polynomial `4599` is left aligned as `8B32` for Atlas CRCP. The transmitter sends the high eight and next seven remainder bits. The receiver requires zero residue and a recessive CRC delimiter before ACK. Both `lost0` and `fresh` exercise a stuff bit immediately after the last CRC bit.

The [checker](case.py) verifies boot, grants and POPs, checks pad ownership and all 120 ticks of every bit, then removes stuffing and tests the full codeword by binary polynomial division. Nine challenges change a stuff bit, CRC, delimiter, ACK, EOF, transition, overlapping drive, post-loss drive or missing winner ACK. A sample-only check could miss the one-tick edge change. Reading just the bus level could miss an overlapping low driver.

## Limits and references

The source exercises one-shot frames, scripted competition and a missing-ACK error flag. The fixture supplies idle time and a common clock. It omits resynchronization, oscillator drift, transceiver delay, electrical contention, extended and remote frames, fault counters, automatic retransmission and bus-off handling. It does not implement general transmit bit-error monitoring or receiver error signalling. Rejected peer frames simply suppress ACK. Successful test cases check the ACK delimiter and all EOF bits, then wait out intermission. These are functional checks, with no compliance or physical timing claim.

See CAN in Automation on [base-frame arbitration and ACK](https://www.can-cia.org/can-knowledge/can-cc) and [CRC-15/CAN](https://www.can-cia.org/can-knowledge/cyclic-redundancy-check-in-can-frames). The [Bosch CAN Specification 2.0](https://tekeye.uk/downloads/can2spec.pdf), Part A §§3–6, specifies frame fields, the stuffing boundary, the six-bit active error flag and when to start it.
