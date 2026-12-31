# Four wire formats with receivers

[Program generators and pin decoders](direct.py) use one sender on A and a second program on B. B observes only OUT through its own input. It finds the first falling edge and then uses the scheduled rate. The receivers assume ideal clocks and digital levels. They do not acquire an unknown rate or tolerate arbitrary phase drift.

| Format | A / B words | Trials | Core | Observation per trial |
|---|---:|---:|---:|---:|
| Qi SIG | 129 / 66 | 2 | 1 MHz | 22,530 clocks |
| Wireless M-Bus T1 | 221 / 209 | 2 | 8 MHz | 25,150 clocks |
| EnDat mode 1 | 131 / 105 | 3 | 16 MHz | 600 clocks |
| Type A R-block | 172 / 128 | 4 | 25 MHz | 7,150 clocks |

These are four complete format units. Two have a live status or control input. None demonstrates an independent peer completing a session. The wire decoders check timing and framing across the whole observation, including idle. A returned CRC remainder is an observed result that the host checks. The lane does not automatically suppress delivery on error.

## Qi signal strength packet

A drives the binary load-modulation state. The low and high durations in the preamble are each 250 µs. After 12 ones, three 11-bit units carry header `01`, a queued synthetic strength and their XOR. Each unit contains a start zero, eight bits least significant first, odd parity and a stop one. Every bit begins with a transition. A one adds a transition at its center. A computes parity with one feedback bit and emits `01 35 34` or `01 A8 A9`.

B tests both halves of each preamble bit and the start of the strength byte, then XORs the samples in each strength bit. The eight queued results are individual bits in arrival order. Software checks the framing, parity and checksum. Neither a digital ping nor a power circuit is modeled.

References include the Wireless Power Consortium's [Qi 1.3 physical layer, §§2.2–2.4](https://www.wirelesspowerconsortium.com/media/mxdjdezs/qi-v13-comms-physical.pdf#page=11) and [SIG definition, §8.17](https://www.wirelesspowerconsortium.com/media/fxqpba3o/qi-v13-comms-protocol.pdf#page=118).

## Wireless M-Bus T1 meter telegram

At 100 kchip/s, 19 alternating pairs and synchronization `0000111101` precede a format A telegram. OUT identifies the two FSK states with 80 clocks per chip. The first block starts `11 44 43 04 78 56 34 12 01 07`, using a synthetic meter address. The second starts `7A 07 00 00 00 01 13`, a short transport header followed by an eight-bit instantaneous volume record. The two values are 37 and 108 litres. Both blocks end in a complemented EN 13757 CRC, each with polynomial `3D65` and initial value zero.

The generator prepares the fixed prefix and both CRCs. The host supplies six nibbles for the volume byte and its block CRC. A maps each nibble to a balanced six-chip word by a constant-time branch table and appends two alternating chips. B checks preamble and sync, skips the known prefix, decodes all six variable words and returns the nibbles. The pin decoder uses a separate inverse table and divides each received block by the generator polynomial. This covers the digital T1 frame without RF, repetition scheduling or a metering installation.

See EN 13757-4:2019 §7.4.2 and Table 10, [TI SWRA522E, figure 1](https://www.ti.com/lit/an/swra522e/swra522e.pdf#page=6), [TI TIDUDG0, CRC polynomial](https://www.ti.com/lit/ug/tidudg0/tidudg0.pdf#page=19), [OMS Annex D.2](https://oms-group.org/fileadmin/files/download4all/specification/Vol2/4.1.2/OMS-Spec_Vol2_Primary_v412.pdf#page=69) and the [M-Bus data-record examples](https://m-bus.com/documentation-wired/06-application-layer).

## EnDat position cycle

A synthesizes a resolved mode 1 bus. Invert CLK and OUT to recover the 1 MHz clock and data. AUX marks the controller interval. Two initial clock cycles precede mode `000111`. During that interval A also checks those six bits on scripted IN. AUX then drops. A emits the start, a live F1 status sampled from IN, 16 position bits least significant first and five check bits most significant first. Encoder data changes one core tick after each rising clock. The final rising edge leaves the clock high and A returns data to logical low 2 µs later.

Try both jobs with queued `39 A6`. Changing F1 leaves position `A639` intact and changes the transmitted CRC. B starts at the mode suffix, checks turnaround and start, and returns F1, position low, position high and the computed remainder in bits 7–3 of the last byte. The decoder independently checks all three outputs. The clock, turnaround and position width are fixed. The mode bits drive a validity check. There is no autonomous search for an encoder, bidirectional line driver, cable delay compensation or parameter discovery.

The [Analog Devices AN-2634 encoder-read procedure](https://www.analog.com/en/resources/app-notes/an-2634.html) specifies the five-bit calculation over F1 and position with polynomial `2B` including its leading term, zero initial value and complemented result. The five-bit receive loop there clarifies an inconsistent width in the introduction. [TI TIDUAL5, §§6–6.1](https://www.ti.com/lit/ug/tidual5/tidual5.pdf#page=18) distinguishes the command with one error field from commands with additional data.

## ISO 14443 Type A R-block

A emits a reader acknowledgment block without a device identifier. Queue `A2` or `A3` to choose the block number. A low IN selects ACK. High selects NAK. For the same queued `A2`, the resulting bytes change from `A2 E6 D7` to `B2 67 C7`. A calculates CRC-A and the three odd parity bits, then selects each pause from the current and preceding bit. At 25 MHz, 236 clocks per bit give 105,932.20 bit/s, approximately 50 ppm below 13.56 MHz divided by 128. A low pause lasts 64 clocks or 2.56 µs. A one pauses halfway through. A zero pauses at the beginning except immediately after a one.

B checks the start, reconstructs the bytes from late pauses and returns them followed by the two CRC remainder bytes. Software additionally checks early-pause suppression, every parity bit and the end marker. The selector is a bench status input. There is no prior received block, automatic retransmission, activation or RF interface.

See [ST SRTAG2KL-P, §5.3 table 16](https://www.st.com/resource/en/datasheet/srtag2kl-p.pdf#page=33) and [CRC-A at fc/128, Annex A.1](https://www.ecma-international.org/wp-content/uploads/ECMA-340_4th_edition_june_2024.pdf#page=51). The end follows [ISO/IEC 14443-2:2001 §8.1.3](https://ptabdata.blob.core.windows.net/files/2020/IPR2020-01073/v13_ST_1014%20ISO%2014443-2.pdf#page=11), a logical zero followed by a full unmodulated interval.

## Model checks

In each of the 11 trials we substituted a complete symbol or data field and retained the old check value. The software decoders rejected the result. We also flipped each of six EnDat mode bits on each of the three requests. Each altered request faulted in the instruction model.

Run `python3 -IB test/set4/check_direct.py` from the project root for the [model checks](../../test/set4/check_direct.py). The [saved simulation replay](README.md) covers the catalogue trials, without these extra model perturbations.
