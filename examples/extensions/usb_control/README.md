# First eight bytes of a USB device descriptor

One lane acts as low-speed device address 0, endpoint 0. One job spans the complete nine-packet control read. This example covers the first descriptor probe, before assignment of an address.

| Stage | USB host | Atlas | USB host |
|---|---|---|---|
| Setup | SETUP, then DATA0 with `80 06 00 01 00 00 08 00` | ACK | |
| Data | IN | DATA1 with `12 01 00 02 00 00 00 08` | ACK |
| Status | OUT, then zero-length DATA1 | ACK | |

The request selects the device descriptor with index zero and wLength 8. The reply gives length 18, descriptor type 1, USB 2.00, zero device class, subclass and protocol, then maximum control packet size 8.

## Replay from the repository root

```sh
python3 -IB examples/extensions/run.py usb_control
```

To compare new RTL and functional gate traces with the [pinned models and tools](../README.md#fresh-simulations), use a new output directory.

```sh
python3 -IB examples/extensions/run.py usb_control --model both \
  --kit "$KIT" --out "/tmp/atlas-usb_control"
cmp examples/extensions/usb_control/boot.asm /tmp/atlas-usb_control/input/boot.asm
```

## Where the decision happens

The serial host pushes one zero to A before the SETUP token. It stays idle through the entire exchange. The [213-word firmware](boot.asm) requires exact sampled SYNC, PID, fields, check bits and EOP on every incoming packet, including the host's ACK. It packs eight D− levels per comparison and tests D+ for the complementary state on every ordinary symbol. A mismatch stops the job before the next response. An earlier valid handshake or reply remains on the record. Successful completion returns 8 after transmitting and releasing the status ACK.

Each sequence uses the same image. The [pin checker](case.py) verifies both directions, response start and release times, serial receipts, and absence of extra drive. It decodes NRZI and stuffing, verifies PID complements, and divides each protected field including check bits by the USB generator polynomial. It also mutates one descriptor symbol and inserts an ACK after an invalid status packet to test the checker.

The 450,798-clock fixture expects two complete reads around eight negatives. The negatives corrupt SETUP CRC5 or request CRC16, request nine bytes with a correct CRC, change the IN address with a correct CRC, corrupt the host ACK PID, omit the host ACK, corrupt the status CRC16 or shorten the final EOP. The host checks one fault and clears it after a failed job. Error 4 is a deliberate trap on an encoded octet mismatch, 2 is a level mismatch and 1 a timeout.

## Timing and scope

UI3/UI4 are digital D−/D+ inputs, UO1/UO2 are D−/D+ outputs, and UO3 enables the line driver. One bit is 60 clocks at 90 MHz. The peer varies idle time between packets and parks the separate receive inputs at J during device drive. From SE0 returning to J, device responses start after three bits. The scripted peer supplies packets at predetermined times. In negative trials it can continue sending after the device has stopped, testing that subsequent traffic cannot release a reply.

The device recognizes only this exact request and sequence. Incoming check bits are compared with fixed encoded constants and outgoing packets are pre-encoded. No valid packet here requires stuffing. [Variable data OUT](../usb_ls/README.md) covers dynamic CRC16 and stuffing. No enumeration beyond this probe, alternate lengths, retries, STALL policy, hub delays, frame scheduling, jitter, drift, analog signaling or electrical compliance is claimed. The polling limit is 1,024 core clocks per awaited start.

See the [USB-IF USB 2.0 specification](https://www.usb.org/document-library/usb-20-specification), §§5.5.3, 7.1.18.1, 8.3–8.5, 9.4.3 and 9.6.1, for the initial eight-byte read, timing, control stages and descriptor layout.
