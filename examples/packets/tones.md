# Two tone generators and four packet formats

Six programs run on ideal clocks with synthetic data. The first two expose actual square waves. The remaining four expose the binary modulation input. This exercise covers neither analog filtering, inductive coupling, RF nor device interoperability. All bytes enter through the ordinary TX queue.

| Example | MHz | Words A / B | What to look for |
|---|---:|---:|---|
| [DTMF](https://www.itu.int/rec/dologin_pub.asp?id=T-REC-Q.23-198811-I%21%21PDF-E&lang=e&type=items#page=4) | 1 | 145 | Keys 1, 5, 9 and D select four row cycles on OUT and seven column cycles on CLK per repeat. AUX gates 51–53 ms. The decoder measures both frequencies within Q.23's 1.8% window. No summation or distortion test. |
| [ISO 15693](https://www.st.com/resource/en/datasheet/lri512.pdf#page=24) | 27 | 169 | A high-rate Read Single Block reply uses nine fast cycles in 502 ticks and eight slow in 510, nearest ticks for a 13.56 MHz reference. Decode 1,088 cycles, both delimiters, zero flags, four bytes and host CRC with residue F0B8. The last high merges into idle. No reader request. |
| [Bluetooth LE](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core-54/out/en/low-energy-controller/link-layer-specification.html) | 16 | 92 | A channel-38, 1 Mbit/s nonconnectable advertisement carries a static random address and complete name. The host appends CRC24. The lane applies whitening masks. Decoding uses a different recurrence and full polynomial division. One packet per run. |
| [Enhanced ShockBurst](https://docs-be.nordicsemi.com/bundle/nRF24L01P_PS_v1.0/raw/resource/enus/nRF24L01P_PS_v1.0.pdf#page=28) | 16 | 146 / 183 | A 1 Mbit/s, 81-bit packet has a 3-byte address, 9-bit control field and 3-byte payload. The top three bits of the first queued byte set PID and NO_ACK. B returns those three bits right-aligned. No ACK or retry. |
| [CC1101](https://www.ti.com/lit/ds/symlink/cc1101.pdf#page=38) | 4 | 164 / 203 | Nominal 250 kbit/s. Four AA octets, doubled D391 sync, length 4, destination, three bytes, [CRC16](https://www.ti.com/lit/pdf/swra111e). Initial high merges with idle. Whitening and FEC off. |
| [POCSAG](https://www.itu.int/dms_pubrec/itu-r/rec/m/r-rec-m.584-2-199711-i%21%21pdf-e.pdf#page=3) | 1 | 102 | Sync, frame-zero numeric address, five digits and terminator at [2400 bit/s](https://www.swissphone.com/wp-content/uploads/pdf/222391905.pdf#page=33). The lane rotates 417/416/417 ticks. Host BCH and parity are checked from the pins. The preamble and remaining batch exceed the job window. |

Both B programs wait for the first falling edge, verify fixed fields and sample every changing field. A computes CRC16 and B independently integrates the received check bits. B commits four fields and a zero status after a zero residue. On CRC failure it tests LOW during required HIGH idle to force a test fault. This assumes isolated frames and high idle.

## Local checks

Run from the repository root.

```sh
python3 -B breadth/firmware.py examples/packets/tones.py
PYTHONPATH=breadth python3 -B - <<'PY'
import wires
cards = wires.programs(['examples/packets/tones.py'])
plans = [wires.Plan(group) for _, group in wires.grouped(cards)]
assert len(plans) == 5 and sum(len(p.jobs) for p in plans) == 14
PY
```

All 14 model traces decoded and all 14 single-sample flips failed. Both listeners passed at 96, 101 and 163 clocks of launch skew and faulted with a missing peer. The Bluetooth CRC and whitened bytes matched the [Core 5.4 sample](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core-54/out/en/low-energy-controller/sample-data.html) in Vol 6 Part C §4.2.1.

A separate model check rejected 678 more mutations. Per trace, remove either DTMF oscillator or truncate AUX at tick 25,000. For ISO 15693 swap the two bursts of bit 6, 9, 39 or 53 after SOF, one at a time. For the others invert one full cell at every protected position including the check field. That gives 136 LE, 73 ShockBurst, 56 CC1101 and 64 paging mutations per trace. All 258 ShockBurst and CC1101 substitutions also triggered B input faults at 101 clocks of skew. These are interpreter results. RTL and physical verification are separate.
