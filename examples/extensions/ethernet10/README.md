# 10 Mb/s Ethernet ARP responder

Ask for 192.0.2.1 at the digital PHY boundary. Four Atlas lanes can check a broadcast request and send a complete unicast reply from 02:00:00:00:00:01. The requester chooses its own ID *n* from 2 through 254. Its MAC is 02:00:00:00:00:*n* and its IP is 192.0.2.*n*, with the same numeric octet in both.

## Try it

From the project root, generate a cold image, readable assembly, host calls and timed input pins. The optional static audit extracts eight sets of coefficients from the assembled words and compares both directions with 506 independent CRC calculations.

```sh
p=examples/extensions/ethernet10
python3 -IB "$p/case.py" make arp
python3 -IB "$p/audit.py" arp/image.bin
```

Run the project's `test/pins.sv` fixture with `arp/stim.txt` as `stim.txt` in its working directory. Check each resulting `out.hex` using its own path, for example `python3 -IB "$p/case.py" check arp arp/out.hex`. The checker also inverts a complete transmitted FCS bit in memory and requires the decoder to reject it.

## Data path

- **B** waits for RX_DV and samples 72 octets, including seven 55 bytes, D5, an untagged minimum frame and its FCS. It checks the constant fields, zero target hardware address and zero padding. Three ID octets, four FCS octets and a validity marker move to C.
- **C** checks the address relationships, peer range, frame marker and received FCS. **D** computes the reply FCS and carries the approved ID or zero onward. Both FCS operations run on the chip. For this fixed packet family, CRC-32 is an affine function of the eight ID bits. Each lane starts with the all-zero-ID result and XORs the precomputed differences selected by the received bits. This specialization assumes all other covered fields have their specified values.
- **A** checks approval before enabling TX, supplies a gap, then sends the reply with that ID in the destination MAC and both ARP target fields. The host queues eight zero bytes to arm each trial and later reads eight results, seven zeros and the approved ID or zero. It provides no packet data, FCS or acceptance decision. The serial host stays idle throughout each exchange.

The first 17 trials share a cold load with four timing trials. Four good requests cover IDs 2, 37, 170 and 254. Negatives flip a bit in each FCS octet, change all three ID fields without changing FCS, remove or append an octet, change the target IP or sender hardware address with a recomputed FCS, corrupt the preamble, delimiter or padding, and try ID 255. The runt keeps even the missing byte's data levels on RXD while dropping RX_DV early.

## RXD timing checks

The default run appends four trials with peer ID 89, for 21 requests in 473,268 clocks. RX_DV stays fixed. The peer decoder independently samples RXD at the center of each nine-clock bit cell, checks the FCS, and compares the resulting octets with samples one tick later at the receiver's phase. It requires the reply or silence and host result to agree with the specified outcome.

| Request | RXD displacement in clocks | Required behavior |
|---|---|---|
| Damaged FCS | 102 edges shifted by ±1 or ±2 | Silent, result zero |
| Early preamble | One edge three ticks early | Reply to 89 |
| Earlier preamble | Same edge four ticks early | Silent, result zero |
| Valid FCS | 100 edges shifted by ±1 or ±2 | Reply to 89 |

In both early-edge trials, the transition from bit 23 to 24 moves earlier. With four ticks of advance it reaches tick five of bit 23. The center sample still sees preamble byte three as 55, while the receiver sees D5. The FCS remains valid at both phases because it excludes the preamble. This is a sampling-limit witness. The stepped waveforms provide digital test points only. For the original 17 requests and 420,724 clocks, substitute `make-nominal` and `check-nominal` for the two commands.

## Wire contract

The interface is an ideal synchronous serial stream. At 90 MHz each nominal bit occupies nine clocks, LSB first. UI5 is RXD and UIO4 is active-high RX_DV. Hold RX_DV low until armed, then high continuously for one packet from its first preamble bit. B samples the data on tick five of each zero-based bit cell. It checks validity at the end of the final cell and again five clocks later. It assumes contiguous, octet-aligned validity and does not check intermediate dropouts. UO2 is TXD and UO3 is active-high TX_EN. The TX_EN rise starts the first cell. Each 72-byte packet lasts 5,184 clocks or 57.6 µs. The checker measures packet spacing and requires at least 96 bit times.

A real link needs an external PHY and adaptation to this timing. This test varies packet arrival time in core ticks. It excludes recovered-clock error, line coding, link pulses, analog behavior, collision handling, continuous reception, arbitrary addresses, VLANs and arbitrary-frame CRC. Arm one request at a time. Missing RX_DV can stop B on its 4,096-tick wait limit and require cold recovery.

The packet format follows [IEEE 802.3](https://standards.ieee.org/ieee/802.3/10422/) and [RFC 826](https://www.rfc-editor.org/rfc/rfc826.html). The [Ethernet Lite MAC reference](https://docs.amd.com/api/khub/documents/DXkzlCjy38cxQlZIGf4lDA/content#page=6) describes the FCS and gap. Addresses use [RFC 5737](https://www.rfc-editor.org/rfc/rfc5737.html) documentation space.
