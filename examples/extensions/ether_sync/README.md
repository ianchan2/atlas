# Recover a 10 Mb/s Manchester request

Try `python3 -IB examples/extensions/run.py ether_sync` from the root. Look at trials 7 and 8. Both requests last 5,184 clocks. Halfway through, the sender reverses its period offset. The midpoints move up to 27 clocks late or 26 early. Even the best fixed nine-clock sampler, trying every phase and both polarities, misses 247 or 251 bits. The case requires two correct replies to station 89. Trial 9 repeats trial 7 with one FCS bit flipped and must stay silent.

At 90 MHz, UI5 carries a sliced Manchester signal, rising at the middle of a one. UIO4 frames the packet. There is no receive clock input. B samples the first half, polls for the opposite level, then samples again five clocks after the match. Zero bits in positions 0–6 of each octet pulse UO4 low. The monitor recovers midpoints from pin intervals and checks each pulse three clocks later on valid traffic.

E restores bit order and polarity within each byte. [The existing ARP programs](../ethernet10/program.py) check the request on C, compute the reply FCS on D and serialize the reply on A (UO2 data, UO3 enable). F pulls UIO5 low for 17 clocks every 257 clocks. The host arms one request with eight zeros and reads back the result afterwards.

Across 511,084 clocks the checker requires 10 replies and 12 silent rejections. These include flips in every FCS octet, three changed address bytes with stale FCS, incorrect addresses with fresh FCS, a damaged delimiter, a missing midpoint, short and long carrier, and ID 255.

**Limits.** The [fixed ARP family](../ethernet10/README.md) permits IDs 2–254. Tests vary phase, period (up to ±2% stress) and deterministic jitter (±3/8 clock before quantization). These are digital examples with four- or five-clock half bits. B checks carrier at the start and around the end. Missing transitions can time out and stop B. No general line-error detection, continuous reception, Manchester TX, analog PHY or compliance claim.

[IEEE 802.3](https://standards.ieee.org/ieee/802.3/10422/) · [RFC 826](https://www.rfc-editor.org/rfc/rfc826.html) · [Lane timing](../../../docs/lanes.md)
