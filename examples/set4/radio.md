# Five radio and space packet examples

[radio.py](radio.py) supplies five lane A programs and five lane B listeners. Three examples respond to a full packet on IN. With the queued byte held constant, changing the peer changes the decoded output. The other two examples build a broadcast signalling block and a near-field discovery request.

**Evidence here covers the instruction model and stimulus build only.** The examples use synthetic identifiers and data. They do not demonstrate a radio link, an operational station, standards compliance or physical timing.

## Read the pins

Each row uses one idle-high OUT on A. The test fixture connects that output to B's IN. A scripted packet, when present, goes to A's own IN. In the standalone images these are UO1, UI5 and UI3 respectively. A high level represents one in the first four rows. All octets are MSB first. Times count ideal core clocks from A's first instruction. The stop tick is exclusive.

| Complete unit | A / B words | Trials | A input interval | A output interval |
|---|---:|---:|---:|---:|
| CubeSat Space Protocol ping | 109 / 54 | 4 | 20–980 | 1000–1960 |
| CFDP ACK of EOF | 246 / 62 | 3 | 20–3060 | 3100–5020 |
| M17 repeater link setup | 222 / 98 | 4 | 20–4820 | 4860–9660 |
| Digital Radio Mondiale FAC | 182 / 179 | 3 | Idle | 12–1452 |
| NFCIP-1 polling request | 105 / 130 | 5 | Idle | 0–15104 |

The first four programs use **20 MHz divided by 20** for a chosen synchronous 1 Mbit/s processing interface. A packet engine or a channel coder could consume that stream. The standards do not require this internal rate. The one- and two-cell turnarounds are fixture timing. There is no attempt to compress an RF transmission into those windows. In particular, an M17 setup word still needs coding and modulation, and a FAC block normally shares a longer broadcast frame. The last row represents actual envelope timing to the rounding described below.

The software decoder has a known grid and checks the entire capture, including idle margins. A leading or trailing high may merge with idle. B acquires the first low independently and samples near cell centers, allowing for the two input synchronization clocks. B returns selected fields through its own queue. A and B have no shared payload memory.

## Three peer comparisons

### CubeSat Space Protocol ping echo

The [CSP v1 packed header](https://github.com/libcsp/libcsp/blob/develop/src/csp_id.c) has 2 priority bits, two 5-bit nodes, two 6-bit ports in destination-first order, and 8 flags. The [public service numbers](https://libcsp.github.io/libcsp/_modules/csp_types.h.html), [ping handler](https://github.com/libcsp/libcsp/blob/develop/src/csp_service_handler.c) and [reply routine](https://github.com/libcsp/libcsp/blob/develop/src/csp_io.c) specify port 1, echo and endpoint reversal.

Queue node `07` and compare the first two trials. The received packet changes from `46 70 71 00 A5 5A` to `46 70 7E 00 A5 5A`. The reply changes from `4E 3C 41 00 A5 5A` to `4E 3F 81 00 A5 5A`. The client port moved from 49 to 62. Trial three keeps that port and changes just the two echoed bytes.

A checks priority 1, peer node 3, the queued destination, ping service, return port range 48–63 and zero flags. A destination mismatch returns FF with OUT high. A uses the two CRC register bytes as storage for the aligned return port and the first echo octet. A returns the second echo octet. **There is no packet checksum in this profile.** B tests the fixed reply header fields and returns node, port and both echo octets. Routing, link encapsulation and optional services are outside this exchange.

### CFDP end-of-file acknowledgement

[CCSDS 727.0-B-5 §§4.1, 4.2 and 5, tables 5-1, 5-4, 5-6 and 5-8](https://ccsds.org/Pubs/727x0b5e1.pdf#page=75) define the acknowledged small-file directives. The [telecommand check procedure](https://ccsds.org/Pubs/232x0b4e1c1.pdf#page=79) uses polynomial 1021 hex with an all-ones initial register.

The 19-octet EOF has one-byte entity IDs 12 and 34 hex, no error, file size four and a modular checksum equal to the single four-byte word `GEN1`. A tests the first five fixed octets against constants. The generator supplies the CRC state after that prefix. A updates the remainder over the incoming sequence and the checked suffix, then compares all 16 incoming check bits. Switching the polynomial to zero makes the register shift out those bits without disturbing the sequence in RX.

With `01` queued for active status, changing the peer sequence from `2D` to `2E` changes the reply from `2A 00 05 00 12 2D 34 06 40 01 F5 14` to `2A 00 05 00 12 2E 34 06 40 01 1B C6`. Direction reverses while the transaction IDs stay in their original order. Trial three supplies terminated status `02`. [Section 4.7.2, note 2](https://ccsds.org/Pubs/727x0b5e1.pdf#page=66) explains why a repeated EOF still gets an ACK after termination. A computes a fresh ACK check field and returns the sequence. B returns sequence, condition/status and a CRC failure bit. Each trial assumes the stated transaction history. No file transfer, filestore, history tracking or retransmission timer runs here.

### M17 repeater link setup

The [M17 specification §§2.5–2.7, 3.1 and 3.3.1, table 3.10 and appendix A](https://spec.m17project.org/files/M17_spec.pdf#page=39) defines a 30-octet Type 1 link setup frame (LSF). In a local repeat, the relay becomes the source and the original source occupies the first six octets of extended callsign metadata.

A accepts the synthetic destination LABNODE, a fixed five-octet source prefix, one variable source octet, packet mode on channel access number (CAN) 5, empty text metadata and a valid 5935 hex CRC with seed FFFF. It checks the fixed fields and the complete incoming CRC. A mismatch in the address prefix returns FF with OUT high. Other fixed-field and check mismatches cause input test faults. A preserves the final source octet, puts RELAY1 in the source field, emits the original source in META and generates a new CRC. The low CAN bit is one. The queue supplies the upper three bits.

With `02` queued, A1NODE, B1NODE and Z1NODE yield three different extended addresses and check fields. Trial four queues `04` for outgoing CAN 9. A returns the varying source byte. B returns the first TYPE byte, six originating address bytes and a CRC failure bit. Only software interprets the radix-40 names and checks the illustrated letter-plus-1NODE pattern. This is one complete setup unit before convolutional coding, puncturing, interleaving and sync. It does not implement subsequent packet data or repeater scheduling.

## Two generated units

### Digital Radio Mondiale fast access block

[ETSI ES 201 980 V4.2.1 §6.3 and annex D](https://www.etsi.org/deliver/etsi_es/201900_201999/201980/04.02.01_60/es_201980v040201p.pdf#page=46) define the 20-bit channel record, 44-bit service record and complemented eight-bit check used here. The channel value `07080` hex specifies base layer, first block with valid AFS index, RM flag zero, 10 kHz occupancy, short interleaving, 64-QAM MSC, 16-QAM SDC and one audio service. Other channel flags are clear.

A takes a 24-bit service ID, four-bit language and five-bit programme type. The two shorter fields arrive left-aligned in separate queue bytes. A inserts short ID zero, clear access and audio/data flags, and reserved zeros. It accumulates polynomial 1D hex from FF and inverts the result. For example, `15 2A 9C 50 40` becomes `07 08 01 52 A9 C0 A4 00 17`. B extracts ID, language 5 and programme type 8, then returns the full received residue XOR C4 hex. Zero indicates agreement. The decoder also checks channel settings and reserved bits. No audio, SDC, channel coding or OFDM waveform is generated.

### NFCIP-1 passive polling request

[ECMA-340, fourth edition, §§9.3.3, 9.4.2, 11.3.2 and annex A.3–4](https://www.ecma-international.org/wp-content/uploads/ECMA-340_4th_edition_june_2024.pdf#page=22) specifies the fc/64 poll. With a nominal 13.56 MHz field, the target is 211,875 bit/s. The model uses **25 MHz and 59 clocks per half**, or 211,864.41 bit/s, about 50 parts per million slow. Low then high is zero. High then low is one.

A emits 48 zero bits, sync `B2 4D`, length `06`, payload `00 FF FF 00` followed by the slot limit, and a zero-seeded 1021 hex CRC covering length and payload. The five trials exercise every permitted last-slot number, 0, 1, 3, 7 and 15. B tests both halves of preamble and sync, checks complementary halves throughout the rest, and returns slot limit and CRC failure bit. Only the software decoder checks the permitted slot set. The carrier, inductive coupling, keying depth, response slots and target behaviour are outside this request.

## Model evidence

The five standalone images total **1,154,961 stimulus clocks** including boot and host activity. The 19 observation windows total 142,328 clocks. Every prescribed one-sample change failed the pin decoder. The independent receiver model returned the expected bytes for all 57 combinations of trial and launch offset (96, 101 and 163 clocks), and timed out on all 57 missing signals.

- Inverting each complete output cell individually in the first trial of each format produced 559 software rejections and 25 changed CSP decodes. For NFCIP-1 both halves changed together. The CSP echo payload can change undetected by framing.
- In every trial, inverting the final check bit yielded a nonzero B result on checked formats. Changing the CSP source port caused a B input fault. A single CSP payload bit change passed through B as changed data.
- With a fresh valid CRC, a wrong CFDP subtype, wrong M17 metadata type, nonzero FAC reserved bit and invalid NFCIP-1 slot limit each passed the B residue test. The software decoder rejected all four. **A clean residue alone does not establish valid fields.**
- Separately flipping the eight variable input bits or the sixteen CRC bits in the first CFDP and M17 requests caused 48 A input test faults. Foreign CSP and M17 destinations left OUT idle and returned FF.
- Additional A-only checks exercised 480 CSP node/port combinations, every eight-bit CFDP sequence, 26 M17 originator initials, 480 FAC language/programme pairs and all five polling slot limits. Cross-checks included the [M17 table 2.6](https://spec.m17project.org/files/M17_spec.pdf#page=20) values 772B and 1C31 and the [ECMA-340 annex A.4](https://www.ecma-international.org/wp-content/uploads/ECMA-340_4th_edition_june_2024.pdf#page=52) example `03 AB CD 90 35`.

For the standard instruction checks, pass this module to `breadth/firmware.py`. For isolated packing, pass `build`, a fresh directory and the module path to `breadth/wires.py`. Neither operation produces RTL or gate evidence.

Run `python3 -IB test/set4/check_radio.py` from the project root for the [model checks](../../test/set4/check_radio.py). The [saved simulation replay](README.md) covers the catalogue trials, without these extra model perturbations.
