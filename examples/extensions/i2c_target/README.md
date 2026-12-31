# One byte of state on the I²C target

Lane F emulates a register at 7-bit address 0x52 on a 60 MHz core. [The program](F.asm) uses 46 words. SCL is UIO3 and SDA is UIO5. Use the default map with external pull-ups. The lane never drives SCL and drives SDA only low. Queue one zero before START. The controller alone selects read or write. Each operation ends with STOP.

A write receives the address, acknowledges it, receives and acknowledges a byte and stores that byte in private slot 0 after STOP. A read returns the slot MSB first, expects controller NACK and waits for STOP. A different address gets no ACK. The lane sweeps no other addresses, supports no repeated START in place of STOP, and requires rearming between transactions.

The distinction between ACK and commit matters. The controller must provide a timely STOP. The stalled negative transfer sends 0x13 and holds SDA low after the ACK window. The lane times out before the late STOP. The host drains fault 1 and clears the stopped lane. A fresh wire read checks that the old 0xA5 value survived. If the controller loses track of completion, read back before relying on the new byte.

## Check

Run the following from the repository root.

    python3 -IB examples/extensions/run.py i2c_target

See [the replay options](../README.md) for a new simulation. The controller script and independent [bus monitor](i2c_monitor.py) use resolved pins, output enables, external ownership and actual transitions. The script exercises writes, reads, address refusal and a stalled STOP. It checks the host result and injects an extra error in each read to ensure the monitor notices the changed target response. The [timing log](capture/decision.txt) gives measured clock periods and target transitions from the prior falling edge.

The first 45-word attempt released SDA for six ticks between address ACK and a leading zero bit. The monitor rejected that glitch. The corrected read path keeps SDA asserted until the first data instruction. A second replay exposed a checker field mismatch and a one-tick test mutation that merely shifted ACK within its legal setup window. The final check uses measured period bounds and suppresses the entire ACK on each of seven reads. Every mutation must fail specifically at ACK decoding. Across 13 transactions in 294,488 core ticks, target SDA transitions occurred 4–9 ticks after SCL fell.

Nominal 100 and 400 kHz data periods are 600 and 150 ticks. Selected transfers stretch some high phases by one or two ticks. One controller, one target and instantaneous pull-ups are modeled. Setup and ownership are sampled digitally. The case excludes target clock stretching, multi-controller arbitration, analog thresholds, electrical hold margins, metastability and spike filtering. This is a functional subset of [NXP UM10204, revision 7, sections 3.1.3–3.1.6 and Table 11](https://www.nxp.com/docs/en/user-guide/UM10204.pdf).
