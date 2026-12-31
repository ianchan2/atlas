# Nine digital frame examples

Each program emits a complete unit at the named interface. Only OUT is used. Each decoder observes the pin independently of the queued data and checks every sample on a known time grid. There is no paired listener. All addresses, measurements and identifiers are demonstration data. These isolated tests use no transmitters, credentials, station exchanges or connected devices. They establish neither RF performance nor suitability for operational use.

## Framing and assumptions

| Format and technical reference | Work performed on the lane | Interface and limits |
|---|---|---|
| [EM4100 Manchester 64, EM4200 table 6](https://www.emmicroelectronic.com/sites/default/files/products/datasheets/em4200_ds.pdf#page=6) | Generates nine header ones, Manchester data, even row parity from an XOR accumulator, column bits and stop. | Five synthetic octets plus host column parity. At 1 MHz a half-bit is 256 ticks, matching RF/64 at 125 kHz. Single ROM cycle only. |
| [FDX-B, EM4200 figure 6](https://www.emmicroelectronic.com/sites/default/files/products/datasheets/em4200_ds.pdf#page=5) | Inserts ten zeros and one, emits the ID low bit first, clocks only the 64 ID bits into the check register, then emits two check octets and three empty extension octets. Every octet has a trailing one. | Differential biphase before any edge compensation. The 238 + 239 tick halves at 2 MHz yield 4,192.87 bit/s against nominal 4,193.75. The two test IDs use demo country 999. |
| [EPC Gen2 3.0.1, figures 6-9 to 6-11 and section 6.3.1.5](https://ref.gs1.org/standards/gen2/3.0.1/#page=41) | Generates the short preamble including the violation, PC 3000 hex, fixed four-octet prefix, eight payload octets, complemented PacketCRC and dummy one. | Inverted FM0 reference with 50 clocks per half at 16 MHz, 160 kbit/s. No inventory dialog, tag memory operations or assigned EPC. |
| [IRIG-G, RCC 200-16 figure 5-5 and table 5-12](https://irig106.org/docs/rcc/200-16_IRIG_Serial_Time_Code_Formats.pdf#page=47) | Expands seven host BCD octets into 100 pulses. These include tenths and hundredths at slots 45–48 and 50–53, two-digit year, indices and position markers. | Active LOW at 1 MHz. The 20, 50 and 80 µs widths span a full 10 ms word. Assumes the 2000s and unassigned control bits. The existing IRIG-B example covers six slower slots. |
| [ARINC 708, M4K708 appendix A](https://www.artisantg.com/info/excalibur_systems_m4k708_manual_20157214207.pdf#page=32) | Sends both 3 µs syncs, a 64-bit status header and 512 three-bit bins. Label 055 octal is sent MSB first. Remaining fields are LSB first. | One polarity reference, 24 clocks per bit at 24 MHz. Each host value fills 64 adjacent bins in a synthetic 40 NM radial. The observer checks that stripe constraint in addition to the word format. No analog idle level or full scan. |
| [Mode S, ICAO Annex 10 volume IV sections 3.1.2.2–3 and 3.1.2.8.5](https://applications.icao.int/tools/ATMiKIT/story_content/external_files/story_content/external_files/Annex10_Volume%204_cons.pdf#page=74) | Generates the four-pulse preamble and selects the early or late active LOW half for each of 56 DF11 bits. Adjacent pulses can merge. | At 24 MHz a half is 12 ticks. The host prepares DF11, capability 5, synthetic address and 24-bit parity with II zero. No carrier, repetition or live positions. |
| [CCSDS TM, 132.0-B-3 section 4.1](https://ccsds.org/Pubs/132x0b3.pdf#page=65) | Creates the six-octet primary header, serializes eight data octets, computes and appends the frame error control field. | A fixed 16-octet transfer frame, synthetic spacecraft 123 hex, VC3, separate trials with the same counters. Synchronization flag one selects virtual channel access, unused status bits are zero. At a chosen 1 Mbit/s framer interface, before channel coding and the sync marker studied separately in the earlier fragment. |
| [DAB, ETSI EN 300 401 V2.1.1 sections 5.2 and 8.1.3.1](https://www.etsi.org/deliver/etsi_en/300400_300499/300401/02.01.01_60/en_300401v020101p.pdf#page=23) | Adds FIG 0/10 header, end marker, 21 zero octets and complemented CRC to the host's long UTC fields. | One 256-bit FIB at 4 MHz divided by 125, the average rate of 12 FIBs per 96 ms before coding. No multiplex or synchronization channel. |
| [AIS, ITU-R M.1371-5 annex 2 and message 10](https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.1371-5-201402-S%21%21PDF-E.pdf#page=121) | Applies continuous NRZI to training, flags and the stuffed message, with a fixed first 32 message bits. | The host packs fields, reflects octets, computes the FCS and stuffs the body. This profile takes exactly two stuffed zeros at varying positions. At 3 MHz the lane alternates 312 and 313 ticks for 9,600 bit/s. No slot management, modulator or receiver. |

## Checks on the frozen instruction model

The module assembled with the catalogue tools. Both distinct trials of all nine cases decoded successfully. All 18 single-sample flips raised a decoder error. The standalone build packed six images totaling 1,675,390 clocks. These counts cover the model and stimulus build. RTL and netlist replay are separate integration steps.

An additional model check used the demo ID in [Microchip ATA5577C table 6-1](https://static.hit-electronics.com/resources/ata5577c-read-write-lf-rfid-idic-100-to-150-khz-data-sheet-ds70005357b.pdf#page=38). For ID `8000F9D23456789A` in numeric order, removing the control bits and reading the two check octets LSB first gave the published `8D9F`.

A second set of negative controls changed whole symbols while preserving legal cell boundaries. The following OUT intervals are zero-based, end exclusive, relative to first issue. Inverting the listed samples in each trial caused 18 further rejections. A suffix inversion changes a single differential symbol while preserving later transitions.

| Case | Interval | Rejection |
|---|---|---|
| EM4100 | 5120–5632 | Row parity |
| FDX-B | 5485–61056 | ID CRC |
| EPC Gen2 | 2650–13500 | PacketCRC |
| IRIG-G | 520–550 | Nonzero index |
| ARINC 708 | 1608–1632 | Broken fixture stripe |
| Mode S | 408–432 | Reply parity |
| CCSDS TM | 1085–1101 | Frame check |
| DAB | 6263–6388 | FIB CRC |
| AIS | 10320–40633 | FCS |
