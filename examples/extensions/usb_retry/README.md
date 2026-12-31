# Low-speed USB OUT with lost-ACK recovery

Lane A accepts one byte at device address 1, endpoint 1. Suppose DATA0 carrying `5A` arrives intact, but the USB host misses the ACK. When the host repeats that transaction, A sends another ACK and keeps expecting DATA1. The application receives `5A` once. A damaged retry gets no ACK.

This extends [usb_ls](../usb_ls/README.md) in a separate cold image. The [program](boot.asm) uses all 256 words in A. B through F each contain one HALT. The receiver, retry decision and ACK transmitter all run on A.

## Reading the result

The Atlas host reserves two result slots with two zero PUSHes before every exchange. It stays idle throughout the packets and handshake. Read the two successful POPs as **one record** and check the second byte before consuming the first. All values below are hexadecimal.

| Request | USB response | Atlas result | Next expected PID |
|---|---|---|---|
| Valid, expected DATA0 | ACK | payload, `01` | DATA1 |
| Valid, repeated DATA0 | ACK | `00 81` | DATA1 |
| Valid, expected DATA1 | ACK | payload, `00` | DATA0 |
| Valid, repeated DATA1 | ACK | `00 80` | DATA0 |
| Damaged packet in this test | Silence | One fault record | Unchanged |

Bit 7 of the second byte marks a retry. The first byte then contains padding. Bit 0 gives the next expected toggle. This convention distinguishes a real zero byte from a retry even when both first bytes are zero. A retry still consumes two queue slots. A host that treats each POP as an application byte would misinterpret these records. After a fault the host drains the error and uses service 9 to resume A. Every job ends with a POP that must find the queue empty.

## How the lane decides

1. The program checks both lines against the encoded OUT token, including the fixed address, endpoint and CRC5. It synchronizes again at the DATA packet. After the shared SYNC and PID prefix, the fourth PID symbol selects DATA0 or DATA1. Both paths check the complementary line and the remaining PID symbols.
2. A compares the received toggle with private byte 0, initially zero. With polynomial `0001`, eight decoded bits shift the mismatch flag into the high CRC byte and the payload into the low byte. The NRZI decoder carries the run length across PID, payload and CRC, requiring a stuffed transition after six ones.
3. On a match, A reverses the byte for the host and privately stages it with NEXT. On a mismatch, A skips staging and spends the same time in a delay and jump. Both paths check the complete CRC16 using polynomial `8005` and residue `800D`, and check the end of packet. A level mismatch faults with code 2. A bad residue triggers code 4. Either discards any staged byte.
4. Only after those checks does A drive SYNC, ACK and EOP. JLAST distinguishes the already staged job. A fresh job publishes the byte and advances the private toggle with PSTORE. A retry stages zero padding and finishes with HALT, which leaves private state unchanged. Both terminals release the driver on the same schedule.

## Reproduce from the repository root

Use Python 3.10 or newer with assertions enabled. The software review and input builder need only the standard library. Use new output directories.

```sh
python3 -IB examples/extensions/usb_retry/review.py
python3 -IB examples/extensions/usb_retry/case.py make retry-input
```

For paired RTL and functional gate captures use the model tree and binaries described in the [extension runner guide](../README.md).

```sh
python3 -IB examples/extensions/run.py usb_retry --model both \
  --kit "$IHP_LIBS_REF" --bin "$ICARUS_BIN" --out retry-run
python3 -IB examples/extensions/usb_retry/case.py check retry-run/input retry-run/gate/out.hex
```

When the paired capture bundle is present, replay it with `python3 -IB examples/extensions/run.py usb_retry`.

## What to look for

The 406,417-clock schedule has 30 jobs after one boot. Expect 15 ACKs, seven deliveries (`5A FF FC A7 FF 00 00`), eight acknowledgments without delivery and 15 rejections. Five rejections damage retries by changing a data bit, CRC, PID complement, stuff bit or EOP. The exercise includes consecutive retries, stuffing across the PID boundary and stuffing after the last CRC bit. A deliberately changed byte with a valid CRC under an old PID still gets a retry receipt. Two equal bytes under consecutive expected PIDs both get delivered.

[case.py](case.py) regenerates the exact host calls, assembly image and input clocks. Its independent decoder checks every symbol on UI3/UI4, removes stuffing and divides the received polynomial including CRC bits. The serializer uses a reflected recurrence. The checker derives the expected toggle and delivery from valid wire packets. It reads the actual UO0 host replies through [fixture.py](../../../fixture.py), verifies all POP records and checks every clock of UO1/UO2/UO3 for either a correctly timed ACK or idle. It also checks the remaining outputs. Four negative checks remove a retry ACK, corrupt its PID, insert an ACK after a damaged retry and substitute a second delivery in the decoded replies.

[review.py](review.py) interprets the assembled instruction listing from the first token match. It checks the schedule and separately exercises all 1,024 combinations of byte, DATA PID and initial toggle. For bytes `00 5A FC FF`, it flips each of 24 payload or CRC bits individually, then re-stuffs and encodes the packet for both PIDs and toggle states, giving 384 rejected cases. These are software checks. The model omits the wrapper, host transport, queues and instruction fetch pipeline.

## Timing and limits

The ideal peer uses 60 clocks per bit at 90 MHz, or 1.5 Mbit/s. UI3 and UI4 sense D− and D+. UO1 and UO2 carry the corresponding transmit levels, and UO3 enables an external driver. In D−, D+ order, J is 10, K is 01 and SE0 is 00. The separate receive pair rests at J during transmission. From SE0 returning to J, the gap to DATA is three or four bit times and the gap to ACK is three. The ACK occupies 19 bit times including two SE0 and one J.

The scripted peer repeats a request as if it missed an ACK. It does not physically suppress the first ACK. Duplicate detection uses only the expected PID and cannot prove payload identity. The example assumes an already configured endpoint, one armed job per poll and a common timebase. It omits enumeration, bus scheduling, clock drift, jitter tolerance, hub delays, electrical compliance and a physical transceiver. Sampling may miss short glitches. Reset or deselection during ACK can interrupt publication and clears the toggle.

See the [USB-IF USB 2.0 specification](https://www.usb.org/document-library/usb-20-specification), §§5.7, 7.1, 8.3–8.6 for interrupt transfers, signaling, packet fields, handshakes and toggle synchronization. The [Atlas ISA](../../../docs/isa.md) and [job timing](../../../docs/lanes.md#job-timing) describe staging, faults and private state.
