# Seven wired digital frames

[Original programs and pin decoders](links2.py) use the frozen ISA. The separate model passed 19 trials in seven images. B locked to OUT on 16 trials at each of three offsets (96, 101 and 163 ticks) and detected each absent peer. The ISDN decoder needs both rails, so it runs off-chip. All clocks below are ideal. These checks establish neither electrical compliance nor a physical speed rating.

| Source and unit | MHz | A/B words | Trials | What the test establishes |
|---|---:|---:|---:|---|
| [FlexRay 2.1A §§3.2.1, 4](https://www.plus.ac.at/wp-content/uploads/2021/02/FlexRayCommunicationSystem.pdf#page=56) | 80 | 143/141 | 2 | 132 cells × 8 ticks at 10 Mbit/s. Static slot 42, cycle 17, four data bytes, two host CRCs. B checks the header and returns seven bytes. The decoder divides both codewords independently. No TxEN or scheduling. |
| [SAE J1850 §§7.4, 8.6.1, table 1](https://law.resource.org/pub/us/cfr/ibr/005/sae.j1850.2001.pdf#page=10) | 1 | 86/51 | 4 | PWM active LOW at 8 or 16 µs per 24 µs cell. A computes all four published CRC bytes, B receives five bytes, decoder requires residue C4. Raw link vectors without arbitration or IFR. Separate from the existing VPW symbols. |
| [DS1 D4](https://www.dialogic.com/-/media/manuals/docs/digital_network_api_v5.pdf#page=19) | 40 | 112/54 | 2 | 12 × 193 bits, each frame 5,000 ticks, maximum edge rounding 0.586 tick. Four slots repeat six times. B assumes a leading channel zero bit and reads channel 1 in frames 1, 6, 7 and 12. Tests both A/B choices before line coding. |
| [ISDN I.430 §§5.4–5.5](https://www.itu.int/rec/dologin_pub.asp?id=T-REC-I.430-198811-S%21%21PDF-E&lang=e&type=items#page=9) | 24 | 97/– | 3 | 48 × 125 ticks at 192 kbit/s. First B1 = FF and first B2 MSB = 1. Host packs the last 32 ternary cells. Check alignment violation, polarity and each balancing group with D idle. No clock recovery. |
| [Märklin Motorola I](https://sti.passtek.net/revues/Elektor_EN/2002/US200205.pdf#page=43) and [repeat rule](https://sti.passtek.net/revues/Elektor_EN/2000/US200009.pdf#page=44) | 1 | 122/46 | 3 | Each 208 µs pulse cell begins with 26 or 182 µs LOW representing positive rail drive. Two packets, 2 ms pause. B samples both copies. Decoder compares all nine trits in wire order. No rail voltages. |
| [Selectrix SX framing](https://doehler-haass.de/cms/pages/system-spezifikation/bus-protokoll.php) and [timing](https://doehler-haass.de/cms/pages/system-spezifikation/bus-signale.php) | 1 | 78/105 | 2 | 96 × 50 µs, 10 µs T0 low. B reads seven octets 32 µs from each clock edge by locking once to the data prefix. Symmetric test bytes leave bit direction untested. One base frame, no D returns. |
| [Apple LocalTalk RTS](https://www.tmetz.net/os/Apple/Inside_AppleTalk.pdf#page=68) and [FM-0](https://obsoletemadness.github.io/Inside-AppleTalk/books/inside-appletalk-second-edition/A-localtalk-hardware-specifications.html) | 18 | 153/53 | 3 | Sync then 80 bits in 6,250 ticks at 230.4 kbit/s. Host adds FCS and exactly two stuffed zeros. B returns 42 second-half phases. Pin decoder removes stuffing and checks CRC. No contention or later dialog. |

## Reproduce

Run from the release root. The model rejects 19 one-sample flips. The extra 858 changes invert whole fields or pulse widths, drop or add ISDN marks and change single FM-0 bits by reversing the remaining phase. Each must raise a decoder error.

```sh
python3 -B breadth/firmware.py examples/packets/links2.py
PYTHONPATH=breadth python3 -B - <<'PY'
import hashlib, tempfile
from pathlib import Path
import wires as w
files = ['examples/packets/links2.py']
with tempfile.TemporaryDirectory() as d:
    dest = Path(d)/'vectors'
    w.main(dest, 'build', files)
    assert hashlib.sha256((dest/'stim.txt').read_bytes()).hexdigest() == (
        'fd7195e6d4fb948c52ebb2236e8a57696979e8170b3178b55b0d605bfbe73a57')

def edits(name, out, clk):
    if name == 'FlexRay':
        for i in range(12):
            for b in range(8):
                p = 96 + 80*i + 8*b
                yield 0, p, p+8
    if name == 'SAE':
        for i in range(40):
            p = out.index(0) + 56 + 24*i
            yield 0, p, p+8
    if name == 'DS1':
        for p in range(0,60000,5000):
            yield 0, p, p+26
            yield 0, p+26, p+52
    if name == 'ISDN':
        for p in range(0,6000,125):
            yield int(clk[p]), p, p+125
    if name == 'Märklin':
        for start in (1,5745):
            for p in range(start, start+3744, 208):
                yield 0, p+26, p+182
    if name == 'Selectrix':
        for i in list(range(12)) + list(range(14,96,3)):
            yield 0, 50*i+2, 50*i+52
    if name == 'LocalTalk':
        for i in range(16,58):
            yield 0, 313+((2*i+1)*625+8)//16, 6563

total = 0
for c in w.programs(files):
    n = 0
    mem = w.image({'A':c})[1]
    for t in c['trials']:
        pins = w.predict(c,t,mem)
        assert w.inspect(c,t,pins) == 'rejected'
        for j,p,q in edits(c['name'].split()[0],*pins[:2]):
            bad = list(pins)
            line = pins[j]
            bad[j] = line[:p] + bytes(v^1 for v in line[p:q]) + line[q:]
            try:
                c['decode'](*bad)
            except ValueError:
                n += 1
            else:
                raise AssertionError((c['name'],j,p,q))
    print(c['name'], n)
    total += n
assert total == 858, total
PY
```
