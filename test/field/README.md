# Six simultaneous range receivers

In round 2 the simulated JRE radar reports 99 cm. D publishes `00 63 01` to the host and sends `63` to a local display. In round 3 one CRC bit changes. The distance bytes still look good, but D publishes `00 63 00` and keeps the display line idle. In round 6 the CRC is right and the radar says it lost tracking. D suppresses the display again.

All six lanes run different firmware on the same boot image. The host pushes only zeros. A and C issue queries. The test supplies six concurrent serial inputs and drains the results after the last packet. Each display output carries one 115,200 bit/s 8N1 byte per accepted sample, clipped to 255. Full measurements and a final validity byte travel through the ordinary host queues. **Discard the entire record when the final byte is zero.** A failed parse can leave earlier fields in that record.

## Replay

From the project root, use Python 3.10 or newer. The first command needs only the standard library. It rebuilds the firmware and stimulus, checks the saved samples, runs the corruption controls and prints each packet. Omit `--show` for a summary.

```sh
python3 -IB test/field/case.py --show
```

For fresh results, put Icarus Verilog on PATH and point KIT at the [pinned IHP libs.ref](../../docs/verification.md#run-the-simulator). Use new output directories. The standard run compares RTL and functional gates with each other and with the saved capture. The second run changes the readings without changing the programs. Choose any seed. Omit `--rtl-only` to run gates on that seed too.

```sh
work=$(mktemp -d)
python3 -IB test/field/case.py --kit "$KIT" --out "$work/both"
python3 -IB test/field/case.py --kit "$KIT" --out "$work/new" --seed shoreline --rtl-only --show
```

The output includes `program.asm`, `program.bin`, the host schedule, RLE stimulus, simulator logs and raw pin captures. [result.json](result.json) lists every input, observed host record, verified display and first display clock in the saved run. Clocks start at zero. Each [saved line](pins.hex.gz) is six hex digits for UO, UIO enable and UIO data, in that order.

The `shoreline` RTL check changed A’s first reading from 1.234 m to 1.020 m. Its display byte changed from 123 to 102. The generated boot image and host commands stayed byte-identical. The fresh RTL capture hashed to `20059efe13eb97dca34710287ffbf58a3379bc3024d1ec578d9df5b934b410de`. Only the default run has a saved capture and a gate comparison.

## Selection before programming

The source population was the [ArduPilot Copter-4.5.7 rangefinder directory](https://github.com/ArduPilot/ardupilot/tree/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_RangeFinder). Use direct public subclasses of `AP_RangeFinder_Backend_Serial` with matching .h and .cpp names. Exclude Benewake and NMEA because of existing [examples](../../docs/catalogue.md). Sort the remaining twelve implementations by SHA-256 of their unmodified .cpp bytes, then filename. Assign the first six to A–F, with no substitutions.

[draw.txt](draw.txt) records the ordered hashes and names. Its SHA-256 is `3b3b875989ddc75a0dc4ba6401095ee57e9fb29dd6780f0b04caaa22ef28f76c`. The first six lines, including the last LF, hash to `47b418297eb8e4b04e06264c2c436d556a9726db5d0b99ff5e5b10e85818ffdc`. To reproduce the draw from a local copy at the linked commit, run the following. It reads source as data.

```sh
python3 -IB test/field/draw.py "$ARDUPILOT/libraries/AP_RangeFinder"
```

One author chose the population, fixed the ordered list before reading those six implementations and wrote both the programs and the checks. The draw fixes device names. The author chose the packet modes and test cases afterward. These are six new device profiles sharing UART. The exercise has no independently hidden task or third-party execution.

## Wire contracts

Each name links to the pinned implementation used as a reference. All sensor wires carry conditioned 8N1. UIO display outputs use open drain with ideal pull-ups. The [bench](pins.sv) supplies a 7.3728 MHz core clock, so bits last 768, 64 or 16 clocks. The firmware uses map 0.

| Lane and device | Words | Sensor and query | Display | Measurement record before the valid byte |
|---|---:|---|---|---|
| A [WASP](https://github.com/ArduPilot/ardupilot/blob/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_RangeFinder/AP_RangeFinder_Wasp.cpp) | 206 | UI3 at 115,200, UO1 sends `>RNG` and LF | UIO0, whole cm | Four ASCII digits from `< d.ddd` plus LF, in mm |
| B [LV-MaxSonar](https://github.com/ArduPilot/ardupilot/blob/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_RangeFinder/AP_RangeFinder_MaxsonarSerialLV.cpp) | 176 | UI5 at 9,600 | UO4, inches | Three ASCII digits from `Rddd` plus CR, in inches |
| C [LightWare](https://github.com/ArduPilot/ardupilot/blob/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_RangeFinder/AP_RangeFinder_LightWareSerial.cpp) | 76 | UI7 at [115,200](https://ardupilot.org/copter/docs/common-lightware-sf10-lidar.html), UO6 sends `d` | UIO7, cm | Tagged high then untagged low seven bits, in cm |
| D [JRE](https://github.com/ArduPilot/ardupilot/blob/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_RangeFinder/AP_RangeFinder_JRE_Serial.cpp) | 105 | UI6 at [460,800](https://ardupilot.org/copter/docs/common-rangefinder-jae-jre-30.html) | UO7, cm | Bytes 4–5 of a 16-byte RA packet, big-endian cm |
| E [GY-US42v2](https://github.com/ArduPilot/ardupilot/blob/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_RangeFinder/AP_RangeFinder_GYUS42v2.cpp) | 165 | UIO1 at [9,600](https://docs.ardupilot.org/sub/docs/common-rangefinder-gy-us42.html) | UO5, cm | Two bytes after `5A 5A 45 02`, big-endian cm |
| F [US-D1](https://github.com/ArduPilot/ardupilot/blob/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_RangeFinder/AP_RangeFinder_USD1_Serial.cpp) | 145 | UIO3 at [115,200](https://ardupilot.org/copter/docs/common-aerotenna-usd1.html) | UIO5, cm | Two bytes after `FE 01`, little-endian cm |

A uses the [WASP-200 manual, pp. 14–20](https://attolloengineering.com/wp-content/uploads/2021/05/XM000002-007-User-Manual-WASP-200-LRF-Class-1.pdf#page=14) single-shot command and a one-digit metre prefix. The fixture assumes a space after the response marker, ASCII mode, LF and no optional checksum. B assumes external adaptation of the [MaxSonar serial polarity](https://www.cgl.cs.tau.ac.il/wp-content/uploads/2025/06/MB1000_Datasheet.pdf#page=2). A and B validate the decimal syntax and compute the saturated display by adding weighted digit bits in the firmware.

C accepts a binary pair below 12,288 cm. That cutoff excludes the 13,000 and 16,000 lost-signal codes along with other values. D reads the [single-target RA mode](https://github.com/ArduPilot/ardupilot/blob/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_RangeFinder/AP_RangeFinder_JRE_Serial.h), checks tracking and feeds each arriving bit into CRC16. The peer computes the [reflected checksum](https://github.com/ArduPilot/ardupilot/blob/2a3dc4b7bf2507120f7378a7b2fde73185e0c325/libraries/AP_Math/crc.cpp) in software. The checker independently requires the forward CCITT residue `1D0F` after reversing bits in each byte of an intact packet. E uses the [distance data header](https://qqtrading.com.my/sensors/ultrasonic-distance-measuring-gy-us42) and checks the sum of the six preceding bytes. F accepts version 1, with the sum covering version, distance and the extra data byte, excluding `FE`. Both sums wrap at 256.

## Evidence and limits

- **Six of six selected profiles passed their stated tests.** The first assembled image ran unchanged. Its SHA-256 is `d5bec52049cd3feb7d54975d63070b5404806fe378a12528c6c5f9e2344dc27d`. Across nine rounds, 39 packets produced display bytes and 15 were rejected. Every job produced a host record followed by an empty read. RTL and zero-delay functional gates matched over 769,592 sampled clocks on the frozen [wrapper and netlist](../../examples/extensions/profile.json).
- **Rounds 1–3 isolate the readings.** Identical host commands and start offsets give six different display bytes in round 2. Flipping one input bit per lane in round 3 leaves every display quiet. Rounds 4 and 5 exercise clipping. Round 6 includes checksummed status, type and version errors. In round 8 three lanes reject bad headers while the others continue. All six recover in round 9.
- **The checker tests its own sensitivity.** It reconstructs every sensor input and all 23 non-host output bits, then checks boot readback, sampled host headers, parity, phase, acknowledgements and complete queue snapshots. Display offsets are regression values measured in the first RTL run. Fourteen peripheral changes cover wrong data, activity after rejection and incorrect queries. Three more preserve reply parity while changing a measurement, granting a bad packet or reporting an extra byte. Each must fail at the intended check.
- **Only the digital packet exchange is exercised.** The peer sends scheduled data independently of the observed queries. There is no real sensor, continuous-stream synchronization, acquisition delay, initialization, averaging, cable model, baud drift or routed timing. Intervals between packets are compressed, including the WASP single-shot interval. They cannot be used as sensor polling rates. The checks cover the listed syntax and integrity rules. They omit physical plausibility and general error recovery.

[Programs](firmware.py) · [Peer](peer.py) · [Checker](observe.py) · [Run the wrapper](case.py)
