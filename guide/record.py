"""Regenerate the interactive selections directly from the published pin records."""
from pathlib import Path
import itertools
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wave as pins


def segments():
    mixed = ['UO1 SPI', 'PAD4 UART', 'PAD6 SCL', 'UO7 direction', 'UO5 Manchester', 'PAD3 MDC']
    serial = ['EXT0 peer', 'OE0 Atlas', 'PAD0 wire', 'UO4 UART']
    usb = ['UI3 D−', 'UI4 D+', 'UO3 enable', 'UO1 D−', 'UO2 D+']
    eth = ['PAD4 RX_DV', 'UI5 RXD', 'UO3 TX_EN', 'UO2 TXD']
    for center, title, detail in [
        (214342, 'Six edges', 'The peers start at different times. All six lanes change a pin on the marked clock.'),
        (237686, 'A bad stop bit', 'B refuses the damaged request. The UART line stays high. Five other transitions still land on the reference clock.'),
        (261606, 'Change one bit', 'The SPI command changes from 76 to 56 hex. The reply now starts with a one. The other five lanes keep their appointments.'),
        (319414, 'Replace B', 'The five active lanes change pins on the same tick as bit 24 of the memory echo. B stays paused.'),
    ]:
        yield 'mixed', title, detail, center - 360, center + 361, center, mixed
    sensor = ROOT / 'examples/extensions/ibus/observer.json'
    for row in json.loads(sensor.read_bytes())['trials']:
        if row['id'] not in ('sample','next','bad-sum-low','stop-final'):
            continue
        start = row['concurrent_start']
        edges = row['tx_low_or_release']
        place = edges[0] if edges else row['rx_window'][-1]
        message = 'Request ' + row['request'] + ' hex. '
        if edges:
            message += 'The sensor begins its reply after '+str(row['turnaround'])+' clocks and sends '+row['reply']+' hex. B keeps sending on UO4.'
        else:
            message += 'The sensor rejects the packet. OE0 stays low. Check the external waveform and the framing separately.'
        name = {'sample':'Temperature sample','next':'Checksum carry','bad-sum-low':'Bad checksum','stop-final':'Broken stop bit'}[row['id']]
        yield 'ibus', name, message, start, start + 61600, start + place, serial
    yield 'usb_ls','USB OUT','The token and data pass. UO3 enables the ACK three bit times after the end of the data packet.',197300,203640,202280,usb
    yield 'usb_ls','Flipped USB bit','A changed data bit fails CRC16. UO3 stays low during the reply slot.',266390,272780,271496,usb
    yield 'ethernet10','ARP reply','A valid broadcast asks for 192.0.2.1. At the TX_EN rise the unicast reply begins. One bit occupies nine clocks.',198120,209600,204292,eth
    yield 'ethernet10','Corrupt check sequence','Only the first check bit changes. No transmit enable follows this request.',211300,222780,217475,eth
    yield 'spi_target','SPI register','A mode-0 controller writes 96 hex. Clock the register back in the next selection.',197810,199160,198504,['UI3 select','UI4 clock','PAD0 MOSI','UO1 MISO']


def capture():
    cases = []
    for name, group in itertools.groupby(segments(), lambda item: item[0]):
        stim, values = pins.load(name)
        intervals = []
        pos = 0
        for pair in stim.splitlines():
            n, bits = pair.split()
            intervals.append((pos, pos + int(n), int(bits, 16)))
            pos += int(n)
        for _, title, desc, start, stop, focus, names in group:
            assert 0 <= start <= focus < stop <= pos
            data = {k: [] for k in names}
            previous = {}
            speeds = set()
            count = 0
            for lo, hi, inputs in intervals:
                if lo >= stop:
                    break
                if hi <= start:
                    continue
                speeds.add(90 if inputs & 0x40000 else 60)
                for t in range(max(start, lo), min(stop, hi)):
                    count += 1
                    word = int(values[t*7:t*7+6], 16)
                    enables = word >> 8
                    ports = dict(UI=inputs>>8, EXT=inputs, UO=word>>16, OE=enables, PAD=inputs & (~enables | word))
                    for label in names:
                        p = label.split()[0]
                        level = (ports[p[:-1]] >> int(p[-1])) & 1
                        if level != previous.get(label):
                            data[label].append(level if t == start else t-start)
                            previous[label] = level
            assert len(speeds)==1 and count==stop-start
            if name == 'mixed':
                targets=[k for k in data if focus-start in data[k][1:]]
                assert len(targets)==(6 if title=='Six edges' else 5), (title, targets)
            cases.append(dict(name=name, title=title, detail=desc, wave=data, rate=speeds.pop(),
                              start=start, end=stop, cursor=focus))
    return json.dumps(cases, separators=(',',':'))
