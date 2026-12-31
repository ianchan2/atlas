# Five wired computer links

[Programs and output decoders](peripheral.py) · [Model checks](#reproduce-the-model-checks)

Keep the queued bytes fixed and change the peer. On SWD, a WAIT followed by OK adds a second request before the data word. On Bisync, one altered CRC bit replaces the two-byte positive acknowledgement with a NAK. Each row below includes such a comparison. Values written as bytes are hexadecimal.

| Unit | Lane words | Trials | Same queue | What changes at the output |
|---|---:|---:|---|---|
| SWD write | 128 | 5 | `04 03 02 01` | One or two requests, with or without a data phase |
| T=1 block exchange | 171 + 39 on B | 4 | `00` | R-block control byte `90` or `81` |
| Radial Serial Protocol | 85 | 5 | `FE FF` | Data and checksum, or Break and two INITs |
| Kermit | 158 + 73 on B | 4 | `04 3F` | ACK `59` or NAK `4E` with a different check byte |
| Bisync | 218 | 4 | `61` | `10 61` or `3D` |

The peer drives a scheduled digital IN. The lane samples through the two-tick synchronizer. The software decoders see OUT and, where present, CLK and AUX. They never see IN or queued bytes. The harness separately compares return bytes and the complete predicted outputs. A listener on B has only a copy of OUT through UI5. All timings assume ideal clocks. These tests cover logic levels, excluding electrical drivers, termination, clock recovery and contention.

## Arm Serial Wire Debug

[Arm IHI 0031G, sections B4.1–B4.3](https://documentation-service.arm.com/static/622222b2e6f58973271ebc21#page=106) describes the packet phases, clock edges, turnaround and idle requirements.

The host requests a write to an access port with address bits A[3:2] clear. The request byte is `A3`, least significant bit first. At a 20 MHz core clock each SWCLK cycle takes 20 ticks. AUX high means the host drives SWDIO from OUT. AUX low covers one turnaround, three ACK cycles and one turnaround. The target changes IN at rising edges. The three TAKEs observe the preceding falling-edge levels after synchronization. The first request begins at tick 7. Target ACK bits start at ticks 177, 197 and 217. A retry adds 260 ticks.

The host tests the entire three-bit response. OK permits all four queued bytes in order and even parity accumulated by a width-one polynomial. WAIT permits one retry. FAULT or a second WAIT suppresses data. The lane clocks eight idle zeros before stopping. The first return byte holds the final response with ACK[0] in bit 2, giving `04` for OK, `02` for WAIT and `01` for FAULT. The other three return bytes are zero. The decoder returns the observed number of requests followed by any data. It cannot distinguish reasons for the missing data phase.

Assume an established link, one-cycle turnaround and disabled overrun detection. No target selection, register effects, recovery from invalid ACK codes or subsequent confirmation of a buffered write is exercised.

## ISO 7816 T=1

[ETSI TS 102 221 V15.4.0, clauses 7.2.1 and 7.2.3](https://www.etsi.org/deliver/etsi_ts/102200_102299/102221/15.04.00_60/ts_102221v150400p.pdf#page=43) gives the character format, block timing, control bytes and chaining rules.

The terminal has already sent its command. IN carries the first block of a chained card response. The queue specifies the expected send sequence 0 or 1 for this session. OUT represents the terminal contribution to the shared I/O contact. Direct convention, F = 372, D = 1 and a separate assumed 3.72 MHz card clock give 100 µs per elementary time unit. The 1 MHz core uses 12 units per character with even parity and two guard units. Assume CWI = 5. The final incoming character starts at tick 6030. The four responses begin 23.72–23.80 units later, past the 22-unit minimum block guard.

The lane tests a zero address, `20` or `60` control and length two, including character parity. It checks the two information bytes and final check byte using individual parity and an XOR remainder. The polynomial x⁸ + 1 accumulates the bytes after seeding with the checked header. On success the R-block requests the opposite sequence. On information or check-byte parity failure, or nonzero remainder, it requests the original sequence with error code 1. A fixed-header mismatch faults the lane. No activation, APDU processing, additional chained blocks or general recovery runs.

The lane returns the reply control byte. B independently samples all four R-block bytes, testing starts, parity and guard levels. Software verifies their full cells, control values and LRC. The terminal model does not deliver the information bytes to an application.

## DEC Radial Serial Protocol

The [TU58 DECtape II User's Guide, sections 3.2.1–3.2.4 and 4.7](https://www.bitsavers.org/pdf/dec/dectape/tu58/EK-0TU58-UG-004_TU58_DECtape_II_Users_Guide_Dec83.pdf#page=25) defines packet flags, link recovery, byte order and serial format. The example begins while the host awaits permission to send the last two data bytes. Both this link and Kermit use separate receive and transmit lines at 1 MHz, with 104 ticks per bit, one start, eight data bits low end first, no parity and one stop. The resulting rate is about 9615.38 bit/s, 0.16% above 9600.

Continue `10` releases a complete data packet. The first word is `0201` in little-endian order, combining flag and count. The lane adds the queued word and folds any overflow into the low end, propagating a second carry if needed. For `FE FF` the result is `00 02`. For `FE FD` the exact sum `FF FF` stays intact. The codec registers hold intermediate bytes while ordinary instructions do the addition.

An incoming INIT `04` instead causes 12 bit periods of space, two of mark and two INIT characters. The peer supplies Continue at tick 8000. The host receives the initial flag and either zero for data or the next observed flag for recovery. The harness verifies that final Continue value. The lane checks its character framing. No drive commands, end packet, tape operation or modified RSP handshaking is included.

## Kermit

The [Kermit Project packet reference](https://www.kermitproject.org/kpackets.html) defines the short format, sequence numbering, D, Y and N types and the folded six-bit check. Assume an established stop-and-wait transfer of printable data with SOH and CR delimiters. The queue holds the expected data count and unencoded sequence. Input starts at tick 32. Stop bits are sampled near their midpoint so each receiver can re-arm for back-to-back characters.

The lane compares the marker, count, sequence, type and terminator. It accumulates the sum from length through data, adding the weight of each set data bit. Bits 7 and 6 of the low sum byte contribute two and one to its low six bits. The result wraps at 64 and is biased by 32. With sequence 63 and text `AB12`, check `52` produces `01 23 5F 59 3E 0D`. Changing just the check to `53` produces `01 23 5F 4E 33 0D`. An unexpected header or terminator gets no reply. The lane returns encoded length and reply type. It does not unquote or store file contents, negotiate features or manage retransmissions.

B checks the fixed marker, length and terminator. It returns encoded sequence, type and the XOR between its check calculation and the observed check. It uses the type's low bit to select between the two possible sums, which range from 145 to 219. The host checks the full type. Software verifies the entire outgoing packet.

## IBM Binary Synchronous Communications

[IBM's BSC overview, pages 21–23](https://www.bitsavers.org/pdf/ibm/datacomm/GA27-3004-2_General_Information_Binary_Synchronous_Communications_Oct70.pdf#page=23) describes synchronization, padding and transparent text. The [2703 description](https://bitsavers.org/pdf/ibm/2703/GA27-2703-2_2703_Transmission_Ctl_Component_Descr_Sep70.pdf#page=54) specifies which DLEs enter the check. See also IBM's [bit order](https://bitsavers.org/pdf/ibm/370/funcChar/GA33-1510-0_370-115_funcChar_Mar73.pdf#page=191) and [ACK codes](https://bitsavers.org/pdf/ibm/zSeries/pocketGuides/SA22-7871-04_z_Architecture_Reference_Summary_200803.pdf#page=75), and the [DV11 manual, appendix B](https://bitsavers.org/pdf/dec/unibus/EK-DV11-OP-001_DV11_Communications_Multiplexer_Users_Manual_Dec76.pdf#page=88) for the EBCDIC CRC polynomial.

Input and output use an ideal synchronous bit period of 104 µs, with no per-byte start or stop. The 1 MHz receiver locks its sample phase to the first low of the `55 55` pattern. The initial high is indistinguishable from idle. It tests the remaining pattern, a leading SYN pad, two SYNs and DLE STX. One DLE in each doubled pair and the ETX following DLE enter the check. A bare ETX or SYN within transparent data counts as data. The lane processes the two check bytes directly and tests an all-ones pad. Its CRC starts at zero and feeds each byte low bit first through polynomial `8005`.

The first trial carries `10 32 03` with check `E5 FE`. Both remainder bytes must vanish before sending DLE followed by the queued ACK phase, `61` or `70`. A check of `E5 FF` forces NAK `3D`. The last trial ends its check with an unescaped `10`. The lane returns the final control byte. CLK marks the reply cells with rising edges in their centers. AUX stays low. The decoder verifies bit phase, synchronization, control sequence and pad. No modem delays, time-fill insertion, intermediate blocks, automatic alternation of ACKs, payload delivery or retries are modeled.

## Local evidence

The five programs passed the functional model in 22 trials. Both listeners passed at offsets 96, 101 and 163 on their eight trials and timed out without a peer. The standalone build packed four images totaling 1,072,210 scheduled clocks including boot and host traffic. These are stimulus counts. No HDL, gate or bench result is claimed here.

All 22 designated one-sample mutations and 66 complete output-bit inversions were rejected by the software decoders. Additional model checks covered 20 SWD combinations, 102 T=1 errors, 30 carry boundaries, 128 Kermit cases and 32 Bisync errors. Independent listener inputs with a damaged parity bit and check bit caused a T=1 test fault and a Kermit discrepancy of `01`, respectively. These extra checks add no catalogue trials.

## Reproduce the model checks

Run `python3 -IB test/set4/check_peripheral.py` from the project root for the [model checks](../../test/set4/check_peripheral.py). The [saved simulation replay](README.md) covers the catalogue trials, without these extra model perturbations.
