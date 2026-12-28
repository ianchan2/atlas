# Which engine should we test first?

> Historical M0 proposal. See [the M2 decision](003-three-lanes.md) for the implemented design.

**Proposed experiment, pending human review.** Try two small sequencers with independent instruction stores. Compare a fixed two-slot datapath using the same programs. The value to demonstrate is a timing prediction shipped with each program, then checked against external pin traces even while the other lane stalls. No engine, ISA, pin assignment or operating frequency has been selected.

## Decision matrix

The first two rows describe existing designs. The last two are estimates for this project. Program size excludes data buffers and configuration.

| Design | Scheduling and timing | Program storage and loading | Cost and verification risk |
|---|---|---|---|
| [RP2040 PIO, ch. 3](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf) | Four machines per block, one instruction per cycle unless delayed or stalled. [Example full-duplex SPI](https://github.com/raspberrypi/pico-examples/blob/master/pio/spi/spi.pio) takes four cycles/bit. | Host writes 32 shared 16-bit words per block (64 bytes). Four simultaneous reads. | Compact loops, simultaneous pin and data operations. Four read paths and overlapping output priority complicate timing and collision tests. |
| [AM335x PRU](https://www.ti.com/lit/ds/symlink/am3351.pdf) | Two 200 MHz cores. [TI's direct output loop](https://software-dl.ti.com/processor-sdk-linux/esd/AM335X/11_02_05_02/exports/docs/common/PRU-ICSS/Overview.html) takes four cycles per square-wave period before data work. | Firmware in 8 KiB per core, 16 KiB total. | Branches and arithmetic suit complex parsing. A full replica would need 128× our proposed instruction bits, plus memory latency and software tests. |
| **A. Private lanes** | Each lane issues every cycle. A five-operation loop (shift out, edge, sample, edge, loop) needs ≥5 clocks/bit before waits. | Two 32 × 16 banks, 128 bytes total. Host loads while halted. | Two decoders, two short read paths. Test simultaneous activity, independent waits and disjoint output ownership. |
| **B. Fixed slots** | Alternate lanes every cycle, even during waits. Same loop needs ≥10 clocks/bit. | One 64 × 16 store, same payload and host. Select half by slot. | One decoder, longer read path, extra context multiplexing. Verify slot parity after reset and no cross-lane state leaks. |

The counts describe different workloads. Only A and B run the same hypothetical loop. Measure setup, hold, phase, first-bit preload and input latency separately before claiming an SPI rate.

## Computed timing experiment

For an optional SPI **target**, how soon could a waiting lane react to a clock edge? We swept 2,048 phases across two clocks in Python. Assume two input synchronizer stages, a WAIT that consumes the synchronized value on its next eligible edge, then one registered drive operation. Reserve 10 ns for the [organizers' estimated pad and mux round trip](https://blog.janestreet.com/protocol-emulator-asic-competition/) and an illustrative 20 ns for peer setup, skew and uncertainty.

| Scheduling | Response in core clocks | Late at 1 MHz SPI, 30 MHz core | Late at 4 MHz SPI, 48 MHz core | Late at 4 MHz SPI, 60 MHz core |
|---|---|---:|---:|---:|
| A | 3–4 | 0/2,048 | 0/2,048 | 0/2,048 |
| B | 4–6 | 0/2,048 | 1,475/2,048 | 307/2,048 |

Run `python3 tools/timing_sweep.py`. A response at or after the next half-period minus the reserve counts as late. These phase counts describe an idealized schedule. Metastability, real peer timing, physical delay and actual instruction sequences remain untested.

## Proposed budgets

Use 48 MHz for comparisons, 30 MHz as fallback and 60 MHz as stretch. Confirm clock source and jitter separately. Only 60 MHz has explicit board confirmation in the [FAQ](https://blog.janestreet.com/protocol-emulator-asic-competition/).

| Workload at 48 MHz | Core clocks per bit | Acceptance test |
|---|---:|---|
| UART 8N1 at 9,600 / 115,200 baud | 5,000 / 416.67 | 417 clocks gives −0.080% nominal baud error. Check RX start phase and ±2% peer drift. |
| SPI controller at 1 MHz | 48 | Verify full duplex, 24 clocks per half, modes 0–3 with independent peer. |
| I²C controller at 100 / 400 kHz | 480 / 120 nominal | [NXP table 11](https://www.nxp.com/docs/en/user-guide/UM10204.pdf) implies ≥226/192 and ≥63/29 low/high clocks respectively. A 60/60 split fails Fast-mode low time. Budget rise/fall, wait for actual SCL high and check ACK, NACK and stretching. Use external pull-ups. |
| [Low-speed USB](https://www.usb.org/document-library/usb-20-specification) / [10BASE-T](https://www.ti.com/lit/ds/symlink/dp83620.pdf) | 32 / 4.8 | Defer. USB needs NRZI, stuffing, CRC and recovery. Manchester half-bits get 2.4 clocks at 48 MHz or 3 at 60 MHz. Both need electrical interfaces and clock validation. |

## Storage estimate using the pinned process

The [8×4 DEF](https://github.com/TinyTapeout/tt-support-tools/blob/18d837117bb87eb958fb0bd8702b498aed1652f7/tech/ihp-sg13cmos5l/def/tt_block_8x4_pgvdd.def) specifies 1,724.16 × 710.64 µm and 186 rows of 3,580 sites, each 0.48 × 3.78 µm. Gross row area is 1.208 mm² before exclusions. This is different from the organizer’s rounded sum of 32 nominal tiles.

The [CMOS5L cell LEF](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_stdcell.lef) lists dfrbpq_1 as 12.96 × 3.78 µm and mux2_1 as 4.80 × 3.78 µm. Assuming one flop plus one write-enable mux per bit and a binary read tree:

- A uses (1,024 × 12.96 + (1,024 + 992) × 4.80) × 3.78 ≈ 86,743 µm².
- B changes 992 to 1,008 for ≈ 87,033 µm².

Both estimates consume about 7.2% of gross rows before decode, buffering, lane logic and wiring. These are footprint calculations. Only identical mapped and routed runs can establish the actual savings.

## First review and stop conditions

```text
host -> halted loader/readback -> program A -> lane A -> owned pins A
                               -> program B -> lane B -> owned pins B
external inputs -> synchronizers -> independent waits and samplers
```

1. Review a draft 3-input/1-output serial host link, leaving 5 dedicated inputs, 7 dedicated outputs and 8 bidirectional pins. At 1 Mbit/s a full image takes ≥1.024 ms before framing or readback. Preload bounded bursts. A continuous 1 MHz SPI stream would exhaust this link before overhead. Reset, deselection or partial load must inhibit execution and release bidirectional pins until a complete reload.
2. Before RTL, hand-schedule the three base examples. Require ≤32 words per active lane, counted delays, bounded timeout paths and no host intervention inside a byte. Produce an assembler listing with earliest/latest pin transitions and compare against independently decoded traces. Revisit encoding if any example fails.
3. After review, synthesize A and B separately with identical constraints. A uses 1,024 program flops and roughly 2 × 16 × 31 = 992 two-input read muxes before optimization. B needs 1,008 such muxes. Sharing saves little storage. Screen at ≤50% of usable core area for mapped cells to leave room below the template’s 60% placement target, require nonnegative routed setup and hold slack and pass the official flow. Prefer B if it saves ≥15% mapped area while preserving all baseline tests and concurrency. These thresholds are project goals.
4. If storage dominates, evaluate the [IHP 256 × 16 single-port macro](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example) separately. Two occupy about 0.056 mm² before routing and keep-outs. Recheck fetch latency, macro power stripes, LVS, IR connectivity and precheck. Drop stretches before compromising release evidence.
5. Freeze reviewed RTL, toolchain and specification. Give an independent challenger only the published programming interface to implement a previously unplanned benign protocol. Require identical images and stimuli in model, RTL and gate simulation, with independent peer checks and no RTL edits. Preserve failures and report any changes that invalidate the freeze.
