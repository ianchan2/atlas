# Eight digital signalling examples

[The programs](tones7.py) use the normal TX queue and a single Atlas lane per job. These are offline, synthetic traces. The software decoders read sampled output levels without access to the queue. All clocks are ideal. The examples do not exercise a radio, telephone line, access system, device pairing, analog channel or timing closure.

| Format | MHz | Words | Trials | Host inputs and lane behavior |
|---|---:|---:|---:|---|
| [AX.25 UI](https://files.tapr.org/tech_docs/AX25/AX25.2.2.pdf#page=16) | 3 | 132 | 3 | The host packs PID F0, three information bytes and the FCS with three inserted zeros. The lane adds flags, shifted CQ and N0CALL addresses and UI control. Its NRZI output alternates 313 and 312 clocks per bit for [9600 bit/s before modem scrambling](https://www.qsl.net/ve7ldh/ax25.pdf#page=7). The decoder removes stuffing and checks both callsigns and the FCS. |
| [PSK125](https://www.w1hkj.org/FldigiHelp/mode_table_page.html) | 1 | 57 | 4 | One ASCII byte selects e, t, i or r. The lane emits an idle reversal, a [Varicode word](https://www.arrl.org/psk31-spec) and two delimiter zeros as differential phase levels at 8000 clocks per symbol. The decoder reads reversals and finds the delimiter. No shaped carrier. |
| [Bell 103 originate](https://www.tapr.net/product_docs/Pic-E/datasheets/73k302l.pdf#page=3) | 1 | 202 | 2 | The generator computes square-wave crossing times for K and M. The lane selects the differing edges and rejoins the common waveform when phases match. CLK gates 33,333 clocks of 300 baud 8N1. The decoder identifies 1070 or 1270 Hz from interior half-cycles and checks phase through every boundary. No answer channel. |
| [IEEE 802.15.4 ACK](https://www.ti.com/lit/ds/symlink/cc2420.pdf#page=24) | 60 | 255 | 3 | The host queues six nibbles for the sequence number and [FCS](https://onlinedocs.microchip.com/oxy/GUID-4B3D771E-5647-4191-AD45-C897B0D23071-en-US-3/GUID-4B2E0752-A8A7-4D6E-B0A8-067C81AE3FC3.html). The lane adds the preamble, A7 delimiter, length and frame control, then spreads every symbol to 32 chips using two rotating patterns. The decoder independently looks up the 22 words and checks the CRC. OUT carries 2 Mchip/s before I/Q separation. |
| [IEEE 802.11b long PLCP](https://simson.net/ref/1999/802.11b-1999.pdf#page=21) | 55 | 255 | 2 | The host computes both checksums, scrambles and differentially encodes a 1 Mbit/s PPDU. The first 30 phase octets are constants. Eight queued phase octets vary with the [ACK receiver address](https://web.mit.edu/6.263/www/802_11tut.pdf#page=22) and FCS. The lane generates all 3344 Barker chips. The decoder correlates 11 chips at a time and checks the recovered PLCP and MAC fields. No exchange or interframe scheduling. |
| [RadioHead RH_ASK](https://www.airspayce.com/mikem/arduino/RadioHead/classRH__ASK.html) | 1 | 240 | 2 | Four header bytes, two data bytes and a host FCS follow a fixed count. The lane sends 36 training bits and B38 sync, then selects high and low nibble codes with equal dispatch time at 4000 bit/s. The decoder checks the [six-bit alphabet](https://www.vincenzov.net/tutorial/elettronica-di-base/Trasmissioni/laboratorio/vw.htm), byte count, headers and CRC. |
| [EnOcean ERP1](https://www.enocean.com/wp-content/uploads/support/download/EnOceanRadioProtocol1.pdf#page=9) | 1 | 82 | 2 | One [1BS data byte and four sender bytes](https://www.enocean-alliance.org/wp-content/uploads/2019/11/EEP_Specification_v3.0.pdf#page=13) enter the queue. The lane adds a variant 2 start, D5, status 80 and CRC-8. Each 12-bit unit has inverse markers after bits 5 and 2, then sync or EOF. HIGH represents low power. The decoder divides the recovered packet by the CRC polynomial. No repetition schedule. |
| [PT2262 RF format](https://www.futurlec.com/Datasheet/Others/PT2262.pdf#page=7) | 1 | 95 | 2 | The lane repeats a synthetic eight-trit address, a queued four-bit value and sync four times. With an assumed 50 kHz encoder oscillator, active-low pulses last 80 or 240 clocks. The decoder distinguishes floating trits and checks all four code words for agreement. Only logic levels are modeled. |

The two spread-spectrum programs return queued selectors or phase bytes through the lane's working register. ERP1 returns four ones from the coding instruction and a final zero CRC residue. These are register checks. No second lane receives the frames. A final HIGH or an initial HIGH can merge with idle, so the decoder checks the complete nominal window and the observable edges.

## Model checks

Use the catalogue's `breadth/firmware.py` with this module as its input. For a standalone packing check, pass `build`, a fresh directory and the module path to `breadth/wires.py`. This group alone packed into four images and 1,517,413 clocks including host transactions. All 20 trial traces decoded, and all 20 prescribed single-sample changes were rejected.

Additional model checks exercised all 256 IEEE 802.15.4 sequence numbers, all 256 RadioHead pairs of a byte and its complement, and all 16 four-bit trinary-frame data values. Each decoded correctly and rejected the prescribed sample change. The [802.11b section 18.2.3.6 example](https://simson.net/ref/1999/802.11b-1999.pdf#page=25) also matched the host CRC in transmission order.

Eight further changes to the first trial of each program were rejected. For the following positions count from zero at the first on-wire cell.

- Invert AX.25 cells 140 and 141, PSK125 symbol 3 or all 11 chips of WLAN symbol 246.
- Replace both IEEE 802.15.4 sequence-number symbols, both RH_ASK data bytes, the ERP1 data word or the first PT2262 code word with those from trial two, leaving the rest unchanged.
- Insert a one-clock high on the Bell gate before the character starts.

The checks above use the instruction model. Independent RTL and gate captures are separate evidence.
