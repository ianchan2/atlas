# Five wired exchanges

[Programs and pin decoders](fieldbus.py) model a PLC link, a building status station, two utility outstations and a semiconductor factory host. Each example has a pair of trials with identical queued bytes and different peer traffic. All five include a second program that listens to the resulting output.

## Follow a meter reading

Queue `15 84` for the DL/T 645 meter. The two bytes are the low packed decimal digits for phases A and B. The shared high byte is `23`. The peer requests phase A with identifier `02010100` or phase B with `02010200`. The meter checks the request, selects a queue position, checks its decimal digits and computes the reply sum. Hexadecimal bytes below appear in wire order.

| Phase | Last six bytes on IN | Last eight bytes on OUT | A returns | B returns | Reading |
|---|---|---|---|---|---:|
| A | `33 34 34 35 B6 16` | `33 34 34 35 48 56 D6 16` | `01 D6` | `01 15 D6` | 231.5 V |
| B | `33 35 34 35 B7 16` | `33 35 34 35 B7 56 46 16` | `02 46` | `02 84 46` | 238.4 V |

The data field carries a per-byte offset of `33` hex. For example, `84` becomes `B7` on OUT. B subtracts that offset and passes the received checksum to the host. The software decoder checks the sum directly on the transmitted bytes.

## Pin and timing conventions

The ideal clock is 1 MHz. IN is a scripted stream on UI3. A drives OUT on UO1 and the harness connects UO1 to B's UI5. B sees only A's side of the exchange. The software decoder receives only output samples. The model checks A's and B's return bytes separately. No external driver, voltage levels, bus direction control, bus resolution or electrical margins are modeled.

All characters use high idle, low start, eight data bits least significant first and one high stop bit. 8E1 adds even parity. A 104-tick bit gives 9,615.38 bit/s and a 52-tick bit gives 19,230.77 bit/s, about 0.16% fast relative to 9,600 and 19,200. The peer uses the same grid. Each start search has a finite limit. Selected B searches allow 13,312 ticks for the first reply or the gap across the SECS-I primary block. The lane searches for a low start, samples within each cell and uses a degree-one remainder for parity where required. The software decoder requires constant levels throughout every cell. Its intercharacter bounds describe these experiments. Each job starts with fresh state and the input schedule assumes a cooperating peer. The peer cannot adapt to unexpected output.

| Program | Words A / B | Trials | Format | Queue held fixed | Peer change and decoded result |
|---|---:|---:|---|---|---|
| 3964R | 123 / 83 | 4 | 104 ticks, 8E1 | `10 37` | Initial DLE or NAK changes the number of STX attempts from one to two. |
| OSDP | 124 / 91 | 5 | 52 ticks, 8N1 | `01` | POLL gets ACK. LSTAT gets a tamper report. |
| IEC 60870-5-101 | 188 / 166 | 4 | 52 ticks, 8E1 | `01 D4` | Class 1 gets a single-point event. Class 2 gets scaled value 212 and access demand. |
| DL/T 645 | 246 / 126 | 4 | 52 ticks, 8E1 | `15 84` | Changing the requested phase selects a different reading and sum. |
| SECS-I | 165 / 112 | 4 | 52 ticks, 8N1 | `01` | Changing the system byte from `05` to `3A` changes both the echoed tag and the S1F2 sum. |

## What each program checks

**3964R.** A requests permission with STX. NAK causes one more connection attempt. After DLE, A doubles each data DLE and forms the longitudinal XOR over the actual transmitted data including duplicates and the DLE ETX terminator. It requires final DLE and returns the first and last peer responses. B uses the extra permission interval to distinguish a retry from an ordinary first data byte of `02`. It checks duplication and returns two logical bytes plus the BCC. The software decoder checks the XOR. No connection collision, full timeout policy or block retransmission is exercised. See [Siemens CM PtP §§4.4.4–5](https://cache.industry.siemens.com/dl/files/093/59057093/att_896038/v2/s71500_cm_ptp_function_manual_en-US_en-US.pdf#page=55) and the [worked BCC example](https://cache.industry.siemens.com/dl/files/641/2042641/att_53225/v1/s7400_cp440_manual_en_en-US.pdf?download=true#page=37).

**OSDP.** Address 7 accepts two seven-byte requests with sequence 1, including the respective fixed checksums. The station assumes an established session with no unreported changes. POLL gets the fixed ACK packet. LSTAT gets LSTATR with queue bit 0 for tamper and bit 1 for power failure. A returns the command code. B checks length, command-specific reply, flag ranges and two's complement sum, then returns reply code and check byte. The 1,797–1,814 µs turnaround allows two idle characters plus a mark character. No event queue, sequence history, CRC mode or secure channel. See [SIA OSDP 2.1.5 §§2.7, 3, 4.1, 4.5 and 5.5, Appendix A](https://s3-us-west-1.amazonaws.com/ptab-filings%2FIPR2023-00046%2F1014#page=9).

**IEC 60870-5-101.** A checks a whole unbalanced fixed poll including FCV and FCB both set, address 7, checksum and end. Both replies carry a complete variable-length FT1.2 frame with one application object. Link address, cause and common address occupy one byte each. Object addresses occupy two bytes. Class 1 reports object 100 as [M_SP_NA_1](https://infosys.beckhoff.com/content/1033/tf6500_tc3_iec60870_5_10x/984450827.html) with spontaneous cause 3. Queue byte one holds the point and quality flags. Class 2 reports object 101 as [M_ME_NB_1](https://infosys.beckhoff.com/content/1033/tf6500_tc3_iec60870_5_10x/984100363.html) with cyclic cause 1, zero upper value byte and clear quality. Queue byte two supplies the low value. The pending event sets ACD on the class 2 response. A returns poll control and computed sum. B checks both length copies, fixed fields, parity, reserved point bits and end, and returns type, variable byte and check byte. Software verifies the sum. No reset, FCB history or continuing polling. See [ABB §§1.2–1.4](https://library.e.abb.com/public/08d6bcc883a1159ec1257b0c0056134c/rec523_IECprotENc.pdf#page=7) and [Beckhoff cause assignments](https://infosys.beckhoff.com/content/1033/tf6500_tc3_iec60870_5_10x/983625099.html).

**DL/T 645-2007.** A checks four `FE` wake bytes and a 16-byte read request for meter 000000000001, including the identifier-specific sum. The request ends at tick 11,620. The 18-byte reply starts at 32,117 or 32,118, within the specified 20–500 ms response interval. The emitter adds three mark ticks before the phase selector and one before the low reading byte. B waits 20,480 clocks before searching for the start, checks the fixed fields and parity, and returns phase, low digits and sum. Only two synthetic voltages in the range 230.0–239.9 V are available per job. No sensor conversion, subsequent frame or optical link. See [DL/T 645-2007 §§5, 7.1 and Annex A](https://www.hodacigna.com/static/upload/file/20231011/1697020286775347.pdf#page=13).

**SECS-I.** The equipment sends ENQ, waits for EOT, then sends one S1F1 block. The host checks the header, queued device ID and both checksum bytes before ACK. A second ENQ/EOT exchange reverses direction. A returns an S1F2 block containing an empty list, waits for ACK and reports the received system tag. The device is 1 or 2 and the four system bytes are `00 00 00 tt` with `tt` from 0 to 63. The fixed fields keep the primary sum in `01xx` and the reply sum in `00xx`. A calculates the variable low bytes. B checks the host controls, header, empty list and restricted sum and returns device, tag and a success byte. The decoder adds every block byte except length and the two check bytes. No multiblock, contention, duplicate or retry handling. See [SEMI E4-0699 §§4–7](https://cfile202.uf.daum.net/attach/237BE146521E18FC08DFE0#page=5) and the [S1F2 host exception in the KIGEM manual](https://download.tek.com/manual/KIGEM-901-01B_Sep_2019.pdf#page=261).

## Software evidence

All 21 jobs passed the assembler and instruction model, including B at three launch offsets. The largest assembler upper bound on a successful path is 62,420 clocks for the meter on A, below the 65,536-clock watchdog. Branches, polling and possible input faults preclude an exact fixed runtime. Removing its input caused 63 listener timeouts. All 21 specified output sample flips were rejected. A separate model check flipped a complete data cell in each output check byte and repaired character parity where present. All 21 still had valid character framing. Software rejected all of them. B signaled a mismatch for OSDP and SECS-I and returned the changed check byte in the other three examples.

Changing the first 3964R permission to an unsupported byte left just the initial STX. Bad request sums left OSDP, IEC and DL/T silent. A bad SECS-I primary sum elicited EOT then NAK. These are bounded fixture behaviors. Failed byte comparisons fill remaining results with `FF`, which can also be a legal data byte. Physical stop and parity errors fault a TEST instruction. Missing peers time out in WAIT. These local faults do not implement protocol recovery.

An additional 880 software iterations exercised 256 data pairs on 3964R, both OSDP commands for all four status combinations, 32 legal IEC point bytes and 256 scaled values, 100 BCD bytes on each meter phase, and 64 tags on each SECS device. All 312 invalid phase and BCD combinations also left the meter output idle. These checks are separate from the 21 trials. No RTL, gate or bench result is claimed here.

### Reproduce the main checks

Run `python3 -IB test/set4/check_fieldbus.py` from the project root for the [model checks](../../test/set4/check_fieldbus.py). The [saved simulation replay](README.md) covers the catalogue trials, without these extra model perturbations.
