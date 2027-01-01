# USB low-speed EP0 through address assignment

Watch `status-lost` through `commit` in the decision log. Address 0 returns a DATA1 zero-length packet three times. A missing ACK and a damaged ACK leave the address pending. Only the third attempt receives a valid ACK. The next SETUP at 0 gets silence and a supported request at 5 succeeds.

One cold image covers 44 transactions in 512,760 clocks. Lane A runs [254 words](boot.asm). The serial controller repeats exactly the same 7,100-clock poll each time. It pushes zero, waits through the transaction, reads one result, attempts service 9 and verifies an empty queue. Service 9 clears a drained fault and is refused after success. Only the USB receive pins vary between polls. Lane B generates 25,760 checked pulses on UO4 while computing seven seeded CRC-8 results.

## Read the trace

A successful POP reports the new private byte in hex. Bit 7 selects address 5. A fault POP reports the error instead and leaves the byte unchanged. The log infers state from the packets and checks it against results and subsequent responses.

| Low seven bits | Meaning |
|---|---|
| 00 | Idle |
| 03, 04 | Eight-byte probe, then await OUT status |
| 07, 08, 09, 0A | Full descriptor, next offsets 0, 8, 16, then await OUT status |
| 05 | Status complete, accept repeated OUT status |
| 7F | SET_ADDRESS 5 pending. The status ACK advances 7F to 80 |

The [checker](case.py) expects one probe and two complete 18-byte reads, including status. A fresh SETUP interrupts a partial read and restarts at DATA1. Full reads use DATA1, DATA0, DATA1 with 8, 8 and 2 bytes. Both later packets include stuffing. Six failed IN handshakes preserve the cursor for retry. Nineteen invalid or out-of-sequence transactions require silence.

[Wire decoding](wire.py) checks each clock, removes stuffing and divides received fields including CRC bits. The peer uses a reflected recurrence. Firmware matches fixed line patterns on both pins and transmits packed levels. Nine checker mutations exercise packet, timing, receipt and load failures.

## Reproduce

From the repository root, use Python 3.10 or later with assertions enabled. Follow the [kit setup](../README.md#fresh-simulations) and choose fresh output directories.

```sh
python3 -IB examples/extensions/usb_ep0/review.py
python3 -IB examples/extensions/usb_ep0/case.py make /tmp/atlas-ep0-input
python3 -IB examples/extensions/run.py usb_ep0 --model both \
  --kit "$KIT" --out "/tmp/atlas-usb_ep0"
python3 -IB examples/extensions/usb_ep0/case.py check /tmp/atlas-usb_ep0/input /tmp/atlas-usb_ep0/gate/out.hex
```

The [software review](review.py) interprets assembled words from first issue, omitting fetch, wrapper and serial transport. It checks all 17 reachable states, ACK polling boundaries, 4,094 other IN targets at offset 8, 768 request values (lengths 0–255 and addresses 0–127 at both addresses) and 1,299 single-symbol substitutions. See the [runner guide](../README.md) for paired models and saved replay.

## Limits

UI3/UI4 sense D−/D+. UO1/UO2 drive levels and UO3 enables an external driver. The ideal peer parks RX at J during TX. At 60 MHz each bit takes 40 clocks (1.5 Mbit/s). Replies start 120 clocks after SE0 returns to J. Each WAIT allows 512 clocks. Firmware samples the two lines on separate ticks and can miss glitches.

Only device descriptor index 0 with wLength 8 or 18 and assignment 0 → 5 are implemented. IDs are illustrative. The peer scripts losses and retries, including retrying a final IN after missing ACK. Direct advance to OUT after that loss is unsupported. Unsupported requests get silence. No reset detection, configuration, STALL handling, frame scheduling, clock tolerance, electrical qualification or complete enumeration.

[USB-IF USB 2.0 specification](https://www.usb.org/document-library/usb-20-specification), §§7.1, 8.3–8.6, 9.4 and 9.6.1. Related examples cover the [initial probe](../usb_control/README.md) and [OUT retries](../usb_retry/README.md).
