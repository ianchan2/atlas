# Eight wired bus examples

[Programs and pin decoders](bus7.py) use dedicated digital pins. The input comes from a scripted peer. A high output can represent release on a shared wire, but the experiment does not implement a line driver or resolve simultaneous drivers. Each decoder sees only output levels. The harness separately checks the lane's return bytes against the input scenario.

## One byte, two outcomes

In the CAN FD example, queue `F2 58 07 80`. The last three bytes carry the left-aligned 17-bit checksum. At 16 MHz the lane adds a dynamic stuff bit just after the first four payload bits. It also inserts the complementary bits in the checksum field. The acknowledgement slot starts at tick 880. When the peer pulls IN low for that slot, OUT stays recessive through the end of the frame. Leave IN high instead and OUT goes low for 192 clocks at tick 912. This is a single transmitter's active error flag. The last return byte changes from zero to one. There is no automatic retry.

## What the pins represent

| Program | Words | Trials | Test and limits |
|---|---:|---:|---|
| [SGPIO](https://members.snia.org/document/dl/25923#page=17) | 112 | 3 | CLK runs at 50 kHz. AUX is SLoad, high on each twelfth falling edge. A zero primer establishes a boundary. The second stream sends four drive triplets on OUT and samples twelve IN bits at the falling edges after allowing for synchronization. Replaying the same output with a different return tests both halves. No vendor status meanings are assumed. |
| [SERIRQ](https://www.intel.co.uk/content/dam/www/public/us/en/documents/datasheets/core-m-processor-platform-i-o-datasheet.pdf#page=154) | 54 | 3 | OUT represents the combined bus at two ticks per implicit 24 MHz interface clock. A four-clock continuous start precedes all 21 interrupt slots. IN is a local mode request, sampled during stop. A high selects a two-clock quiet stop and a low selects a three-clock continuous stop. Physical ownership and subsequent cycles are outside the test. |
| [XpressNet](https://www.bsmj.se/wp-content/uploads/2016/02/xpressnet.pdf#page=20) | 46 | 4 | IN carries a marked call at 62.5 kbit/s. The lane recognizes two exact parity-bearing calls for address 1, checks mark and stop, and returns the call byte to the host. A poll opens an 80 µs transmit window for a version or status request. The acknowledgement call produces `20 20` instead. A call to address 2 leaves OUT idle. No station response follows. |
| [J1708](https://ww1.microchip.com/downloads/en/AppNotes/01230A.pdf#page=3) | 77 | 3 | Idle is sampled over the 24-bit priority-seven delay. Nominal 9600-baud characters take 1042 µs each. A scripted echo of MID 129 admits one synthetic byte and an on-lane additive checksum. Receiving 128 instead stops transmission after the MID. Only the contested character is echoed. There is no backoff or J1587 interpretation. |
| [PJDL v5](https://github.com/gioblu/PJON/blob/master/src/strategies/SoftwareBitBang/specification/PJDL-specification-v5.0.md) | 91 | 2 | IN and OUT are inverted. Mode 3 uses 70 µs pads and 28 µs data bits. The lane samples idle with a fixed margin, sends a 140 µs preamble, three initialization pads and a complete [PJON v4 local packet](https://github.com/gioblu/PJON/blob/master/specification/PJON-protocol-specification-v4.0.md#packet-transmission) for destination 12. It computes the header and final check bytes. The header with its check byte has zero residue, so the final computation can restart from zero. The example omits ACK requests, random contention and retransmission. |
| [eBUS](https://adapter.ebusd.eu/Spec_Prot_12_V1_3_1.pdf#page=8) | 118 | 5 | An incoming SYN precedes a private `31 FE F2 40 01` broadcast with one data byte at 417 µs per bit. The lane expands A9 and AA, computes the CRC over the expanded bytes and escapes the CRC too. Inputs 64 and 67 hex produce those two reserved CRC values. The final SYN frees the bus. The example assumes uncontested access and assigns no equipment function. |
| [AVC-LAN](https://geier99.de/wiki/lib/exe/fetch.php?media=avc-lan%3Atoyota_corolla_mp3_project.pdf#page=2) | 142 | 4 | Active-low OUT models a directed [IEBus write](https://www.geier99.de/wiki/lib/exe/fetch.php?media=avc-lan%3Anec_iebus_upd72042_datasheet.pdf#page=13) from 110 to 440 hex. The lane generates data parity and samples the peer's ACK extensions on IN. Missing the address or length ACK stops the transfer. The decoder accepts those shorter prefixes separately from a full one-byte payload. Timing uses the observed 40 µs profile, with a [165 + 30 µs start](https://github.com/instalator/AVC-LAN-Toyota/blob/master/AVCLanDriver.ino). These are link data, without application commands or retries. |
| [ISO CAN FD](https://can-cia.org/fileadmin/cia/documents/publications/cnlm/previous_issues/15-1_cnlm.pdf#page=10) | 124 | 4 | ID 123 hex, one byte, [rate switching](https://kvaser.com/can-fd-protocol-tutorial/) at the 75% sample points. Bit widths are 32 clocks at 500 kbit/s and eight at 2 Mbit/s. BRS lasts 26 ticks and the CRC delimiter 14. The host computes [CRC17](https://can-cia.org/can-knowledge/cyclic-redundancy-check-crc-in-can-frames). Firmware selects the dynamic stuff path and Gray count, inserts fixed stuff bits and monitors ACK. The [error flag](https://forum.opencyphal.org/uploads/short-url/Qghe1VMkyANq5O9Y2fzGbW19Sz.pdf#page=25) assumes one active transmitter. No arbitration or error confinement. |

The CAN FD host helper rejects bytes that need dynamic stuffing anywhere other than immediately after the upper nibble. It also rejects a trailing five-bit run. Of 256 possible payloads, 223 fit this program. Direct queue writes bypass that host check. The decoder removes stuffing independently and verifies the Gray count, even parity and the polynomial remainder.

## Check the controller too

After `python3 -IB collection.py build /tmp/atlas-inputs`, run `python3 -IB test/check_ebus.py /tmp/atlas-inputs`. This reads the five incoming SYN characters directly on UI7 in packed image 15. The receiver and test controller originally shared a reversed symbol sequence that encoded `54`. The corrected stimulus derives the eight bits from the integer `AA` in least-significant-bit order. The firmware tests the levels explicitly. The decoder checks every clock of all ten cells, including start and stop.

## Checks

All eight programs assembled and all 28 trials passed the timing model. Each trial flips one captured output sample and requires the decoder to reject the image or return different data. All 28 mutations were rejected. A separate model sweep exercised all 256 successful data values in J1708, PJDL, eBUS and AVC-LAN, and all 223 admitted CAN FD values with ACK. The sweep does not add trials to the catalogue.

The CRC conventions use the [PJON reflected tap order](https://github.com/gioblu/PJON/blob/master/src/utils/crc/PJON_CRC8.h) and the [eBUS unaugmented remainder](https://github.com/john30/ebusd/blob/master/src/lib/ebus/symbol.cpp). The latter covers expanded data, excluding the transmitted CRC and final SYN. These are digital examples with ideal clocks. No bench validation or compliance testing is implied.

### Reproduce the extra checks

From the directory containing `bus7.py`, point `PYTHONPATH` at the release's `breadth` directory. The first loop flips whole cells or data intervals in 59 additional checks. For example, changing the middle 13 ticks of a 40-tick AVC symbol produces the other legal pulse width. The receiver has to detect the change by its meaning or parity.

```sh
python3 -B - <<'PY'
import bus7
from firmware import image, predict, inspect, check

# Index, line, tick, length. The last range flips CRC17 bits, skipping fixed stuff.
def edits(i):
    if i == 0:
        yield 'aux', 462, 18
    if i == 1:
        yield 'out', 14, 2
    if i == 2:
        for b in range(8):
            yield 'out', 225+16*b, 16
    if i == 3:
        for b in range(8):
            yield 'out', 3649+104*b+int(b>2), 104+int(b in (2,7))
    if i == 4:
        for b in range(8):
            yield 'out', 2162+28*b, 28
    if i == 5:
        for b in range(8):
            yield 'out', 25712+417*b, 417
    if i == 6:
        for b in range(8):
            yield 'out', 1975+40*b, 13
    if i == 7:
        for b in range(17):
            yield 'out', 690+8*(b+b//4), 8

for i,c in enumerate(bus7.CASES):
    check(c)
    mem = image({'A':c})[1]
    trial = c['trials'][0]
    traces = predict(c,trial,mem)
    count = 0
    for pin,k,width in edits(i):
        lines = list(traces)
        idx = ('out','clk','aux').index(pin)
        v = lines[idx]
        lines[idx] = v[:k] + bytes(1-b for b in v[k:k+width]) + v[k+width:]
        try:
            c['decode'](*lines)
        except ValueError:
            count += 1
        else:
            raise AssertionError((i,k))
    print(c['name'],count,'edits rejected')
    if i < 3:
        continue
    accepted = 0
    for x in range(256):
        t = dict(trial, tx=bytes([x]), expected=bytes([x]))
        if i == 3:
            t['expected'] = bytes([129,x,(-129-x)%256])
        if i == 7:
            try:
                t['tx'],added = bus7.fd_host(x)
            except ValueError:
                continue
            ack = 872+8*added
            t.update(input=[(ack,0),(ack+32,1)],expected=bytes([x,0]))
        inspect(c,t,predict(c,t,mem))
        accepted += 1
    assert accepted == (223 if i == 7 else 256)
PY
```
