# I²C EEPROM target with atomic page writes

Lane F emulates one two-byte page at seven-bit address **0x52**. The page starts at `00 00` and survives jobs and fault recovery. Reset or deselection erases it. This is volatile EEPROM protocol emulation. There is no programming delay, wear model or nonvolatile storage.

Use the default map at 60 MHz with pull-ups on UIO3 (SCL) and UIO5 (SDA). F only pulls SDA low or releases it. The controller supplies every clock. Before **each** START, push the same five one-byte jobs `00 01 02 03 04` to F. The first job waits for START while the remaining four queue. The host stays idle throughout the exchange, including any repeated START. No host request supplies the address, direction, length, data or read response.

## Wire contract

All numbers below are hexadecimal. `S`, `Sr` and `P` mean START, repeated START and STOP. The controller sends the address and an eight-bit word pointer `00` or `01`. F acknowledges each accepted byte.

* **Page write** — `S A4 pointer d0 d1 [d2] P`. Two bytes replace the page starting at the pointer, wrapping at address 1. A third byte overwrites the first location. For example, `S A4 01 80 FF 00 P` leaves `FF 00` in address order.
* **Random read** — `S A4 pointer Sr A5 data … P`. F sends MSB first and advances modulo two on each controller ACK. The controller NACKs the last byte and issues STOP. Reading three bytes from pointer 1 after the example yields `00 FF 00`.
* Other device addresses, out-of-range pointers and an unmatched read address after Sr receive no ACK. There is no current-address read or single-byte programming operation.

## Why ACK can precede a failed write

[The 152-word program](F.asm) uses two physical pairs of private bytes, slots 0/1 and 2/3. Slot 4 selects the visible pair. Only the final job can change it. A valid write replaces both inactive bytes before publication, so abandoned bytes never need copying back or clearing.

| Payload | Action |
|---|---|
| 00 | Check A4, ACK, receive the word address and end with a store to slot 5. |
| 01 | ACK the pointer. Compare SDA at the next SCL rise and fall. A high then low signals Sr. Run the entire read through NACK and STOP, or collect the first write byte. |
| 02 | ACK the first byte and collect the second. |
| 03 | ACK the second. A low-to-high SDA transition while SCL stays high records a STOP marker in slot 5. Otherwise collect the wrapping third byte. |
| 04 | Accept the marker or ACK the third byte and verify STOP. Toggle slot 4 in one terminal store. |

Each data job stores its byte while SCL is still high. The next job waits for the falling edge before pulling ACK low. The read path holds the read-address ACK until the first SEND to avoid a release pulse before a leading zero. Slot 5 values `FE` and `FF` mean two-byte STOP and skip respectively. Reads and refused requests leave the skip marker. Data bytes can take all 256 values.

Drain the results before rearming. Success returns the pointer, three data positions (third is `FE` for a two-byte write) and new selector. A read returns the pointer, `FF` and three zeros. On fault, drain through the error, discard unused launches with [service 10 and clear with 9](../../../docs/host.md#services-and-faults). If completion is uncertain, check the page by reading it.

## Replay and checks

From the repository root, use the [extension runner](../README.md#fresh-simulations) with the appropriate model and kit. For example, for a new RTL trace use

    python3 -IB examples/extensions/run.py eeprom --model rtl --kit "$KIT" --out "/tmp/atlas-eeprom"

For a separate input and trace review use

    python3 -IB examples/extensions/eeprom/case.py make INPUT_DIR
    python3 -IB examples/extensions/eeprom/case.py check INPUT_DIR TRACE

[The case](case.py) schedules 16 exchanges in 405,729 clocks including boot. The host checker verifies every receipt. An independent [wire decoder](monitor.py) reconstructs START, Sr, STOP, ownership, octets and ninth bits from the two pull-downs. It checks idle release, sampled setup, clock periods and each driver's changes throughout every low phase. Four negative controls alter only target output enables to remove an ACK, insert a one-tick glitch, cause simultaneous pull-downs or corrupt read data.

One partial write stops after `B2`. Another receives all five ACKs for `A4 01 9C 47 01` but holds SDA low for 1,500 clocks after SCL rises for STOP. Both time out with fault 1. Subsequent reads must still return the original `AD 36` page. An extra fourth data byte gets no ACK and causes fault 2. The next read checks that `FF 00` survived.

## Timing limits

This is a single-controller digital test at nominal 100 and 400 kHz. Low/high times are 306/294 and 90/60 ticks respectively with 0–2 ticks added to high phases. START hold, Sr setup and STOP setup are 300 or 60 ticks. The controller retains data through the falling edge and releases one tick later for target drive. Normal controller data changes occur 24 ticks after the fall. Allow an idle interval for result collection and rearming between transactions.

Use the tested timing range. Firmware polls for STOP in a bounded window and assumes stable data across the sampled high phase. CAP polls have a 1,024-tick budget and the read job must finish before the 65,536-tick watchdog. The examples request one to four bytes. There is no general bus recovery, multi-controller arbitration, clock stretching, spike filtering, analog rise-time model or claim of electrical compliance. See the [I²C bus specification, sections 3.1.3–3.1.6 and Table 11](https://www.nxp.com/docs/en/user-guide/UM10204.pdf) for bus conventions.

Run `python3 -IB examples/extensions/eeprom/sensitivity.py` offline to apply 18 independent edits to the saved digital trace, starting each trial from the same capture. The protocol and host checks reject 13 edits and accept five, including an ACK delayed by one 60 MHz clock within the allowed window. That delay and a UO0 pulse between host frames leave even the summary unchanged, while the exact pin hash distinguishes all 18 edits. These tests measure checker sensitivity at sampled ticks and cannot detect pulses entirely between samples.
