# One-byte USB low-speed OUT

Lane A receives a complete OUT transaction at address 1, endpoint 1. The peer sends an OUT token, then DATA0 or DATA1 with one arbitrary byte and its CRC16. The lane checks the packets and sends ACK at 1.5 Mbit/s. It publishes the byte and the next expected toggle together on release. One cold image holds the 253-word receiver and five parked lanes.

## Replay from the repository root

```sh
python3 -IB examples/extensions/run.py usb_ls
python3 -IB examples/extensions/usb_ls/review.py
```

For fresh RTL and functional gate captures, supply the [IHP kit and Icarus tools](../README.md#fresh-simulations). Use a new output directory.

```sh
python3 -IB examples/extensions/run.py usb_ls --model both \
  --kit "$KIT" --out "/tmp/atlas-usb_ls"
cmp examples/extensions/usb_ls/boot.asm /tmp/atlas-usb_ls/input/boot.asm
```

The runner invokes `case.py make NEW_DIR` and `case.py check DIR TRACE`. Each decision row uses zero-based core clocks. The 313,868-clock exercise expects six ACKs carrying out writes of 5A, FF, FC, A7, FF and 00 in hex. Eleven other jobs must stay silent and return one fault each. Cases cover an unexpected endpoint, bad token CRC, SYNC or PID, stale toggle, SE1, a missing stuff transition, changed data or CRC, truncation and short EOP. In FC a required stuff bit follows the final CRC bit. In DATA0 FF stuffing spans the PID and payload.

## What runs where

- The Atlas host reserves two result slots with two zero bytes before every job. It sends no frames during the exchange. Fault recovery reads the single error and clears the stopped lane before another job. The same image and private toggle persist.
- UI3 and UI4 receive digital D− and D+. UO1 and UO2 transmit D− and D+. UO3 enables the external driver. J is 10, K is 01 and SE0 is 00 in that order. The digital peer parks its separate receive-side stimulus at J during ACK.
- [Firmware](boot.asm) tests the exact encoded token including CRC5, and the SYNC and PID for the expected DATA toggle. It decodes NRZI, checks both levels and consumes a stuffed transition after six ones. A shift polynomial first assembles the byte. NEXT stages it privately. Polynomial 8005 then checks the full received CRC16 against residue 800D. Mismatches deliberately trap with fault 4. Level checks trip fault 2. Both discard the staged result and leave the toggle unchanged.
- [The checker](case.py) verifies the exact stimuli, every host reply and all nonserial output bits. Its packet decoder removes stuffing and divides the received polynomial including CRC bits, independently of the peer's reflected serializer. It also tries a corrupted ACK and a spurious enable after rejection.
- [The static review](review.py) walks instruction timings and checks all 512 byte and phase encodings, all 256 residues and 6,144 single-bit changes in data or CRC. Those counts describe arithmetic tests only. The wrapper exercise has 17 jobs.

## Timing and limits

The ideal peer and core share a timebase. Each bit takes 60 clocks at 90 MHz. The program resynchronizes at each packet start, samples D− 30 clocks into each data bit and 35 into each CRC bit, and checks D+ a few clocks later. It budgets exactly one extra bit for each insertion. From SE0 returning to J, token to DATA takes three or four bits and DATA to ACK takes three. ACK drives 16 SYNC/PID bits, two SE0 bits and one J bit.

This is a prepared interrupt-style OUT exchange. It assumes an already configured endpoint and one armed job per poll. A repeat of an old toggle is rejected silently. USB lost-ACK recovery instead requires re-ACK without a second delivery. No enumeration, control pipe, bus scheduling, hub delays, duplicate recovery, clock drift, jitter tolerance, analog PHY or electrical compliance is demonstrated. Sampling can miss short glitches. Reset during ACK can interrupt publication.

See the [USB-IF USB 2.0 specification](https://www.usb.org/document-library/usb-20-specification), §§5.7, 7.1.8–7.1.10, 7.1.18.1, 8.3.5, 8.4–8.6, for interrupt transfers, line coding, packet timing, CRCs and retries.
