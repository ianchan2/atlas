# When a sixth one changes the packet length

A USB low-speed IN token has 11 bits of address and endpoint information. The host gives Atlas just those bits, packed low byte first. One 139-word [program](../examples/usb.asm) sends the token. It runs at 90 MHz, so each bit at 1.5 Mbit/s takes 60 clocks.

Try address 63, endpoint 10. The host queues `3F 05`. The first eleven bits after the identifier, before stuffing, are `11111100101`. The five checksum bits are `11111`. Together they contain two runs of six ones, the second ending on the last bit of the checksum.

```text
Payload and CRC      111111  0010111111
With stuffed zeros   1111110 00101111110
```

Both zeros take a whole bit time. The final one postpones the end of the packet even though the checksum is complete. Omitting it would let many ordinary examples pass.

## What the program does

1. Load the polynomial x⁵ + x² + 1. Atlas stores the lower five coefficients left-aligned in 16 bits, giving `2800` hex. Start the remainder at `F800`.
2. Feed the first eight payload bits through CRCP in wire order. Emit the fixed synchronization and IN identifier. Fold the last three bits into the remainder as the second byte becomes available.
3. Complement the remainder. Send bits 15 through 11. The same subroutine handles the address, endpoint and checksum, so it remembers a run across field boundaries.
4. Emit the end marker for two bit times and return to idle for one.

The lane has a five-one stuffing instruction. USB needs six. This program uses the more general NRZI instruction, remembers a countdown in RX and inserts a zero in software. A zero changes the line level, a one keeps it. The three paths through the subroutine take the same time to reach the first SEND. The insertion path takes exactly 60 extra clocks.

## Where the example ends

UO1 represents J high and K low. UO2 requests single-ended zero from a separate line driver. An [independent decoder](../breadth/cards/usb.py) checks the widths, removes stuffed bits, verifies the identifier and checks the reflected CRC residue. The [model sweep](../breadth/usb_sweep.py) exercises all 2,048 bit patterns, including reserved combinations. Of these, 1,858 require no insertion, 185 require one and five require two.

Try trial 8 in the [catalogue](catalogue.md). Lane A returns its stuffing counter and checksum state, `06 00`. A software decoder reads address `3F` and endpoint `0A` from the captured pins. This case uses a single lane.

The sweep uses the instruction model. The [catalogue](catalogue.md) lists the cases also run in RTL and functional gate simulations. This example does not implement a USB transceiver, a device's response, a transaction scheduler or enumeration.

[USB 2.0 specification](https://www.usb.org/document-library/usb-20-specification), sections 7.1 and 8 · [Codec instructions](isa.md) · [Return to the guide](guide.md)
