"""Draw the two live_memory reads from the saved wrapper pins and checked inputs."""
import argparse
import gzip
import json
import sys
from hashlib import sha256
from itertools import groupby
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples.extensions.live_memory import case

CAPTURE = ROOT / 'examples/extensions/live_memory/capture'


def measurements():
    bench, files, bus, _, _ = case.schedule()
    record = json.loads((CAPTURE / 'receipt.json').read_bytes())
    files['calls.json'] = json.dumps(dict(clocks=len(bench), calls=bench.calls), indent=2).encode()
    files['stim.txt'] = ''.join(f'{sum(1 for _ in group)} {v:05x}\n'
                                for v, group in groupby(bench.stim)).encode()
    assert {k: sha256(v).hexdigest() for k, v in files.items()} == record['inputs']
    raw = gzip.decompress((CAPTURE / 'pins.hex.gz').read_bytes())
    assert sha256(raw).hexdigest() == record['capture']['gate'] == record['capture']['rtl']
    pins = [int(row, 16) for row in raw.splitlines()]
    assert len(pins) == record['clocks'] == len(bench)
    case.compare(bench.stim, pins, bus['quiet'], bus['swap'])

    def read(window):
        lo, hi, rate = bus[window]
        # Mask host UI0..2 only for the I²C decoder. Keep the actual pin words.
        external = [(v & ~0x700) | 0x400 for v in bench.stim[lo:hi]]
        words = pins[lo:hi]
        wire = case.decode(external, words, rate)
        assert rate == 100 and wire['messages'] == [(b'\xa4\x00', '00'), (b'\xa5\xad\x36', '001')]
        # UIO5 resolves high only with controller and target both released.
        sda = [int(bool(v & 32) and not (p & 0x2000)) for v, p in zip(external, words)]
        marks = [t for t in range(1, len(sda)) if external[t] & 8 and sda[t] != sda[t-1]]
        spans = []
        for (data, _), cells in zip(wire['messages'], wire['cells']):
            for j, byte in enumerate(data):
                spans.append((cells[9*j][0], cells[9*j+8][2], byte))
        return sda, marks, spans

    quiet, marks, spans = read('quiet')
    live, live_marks, live_spans = read('swap')
    assert (quiet, marks, spans) == (live, live_marks, live_spans)
    swap, = [c for c in bench.calls if c['op'] == 'swap']
    assert swap['lane'] == 'B' and swap['n'] == 8226 and pins[swap['close']] & 0x10000
    # See docs/host.md. Marker, image, complement with echo, then tag.
    first = swap['first']
    echo = first + 4 * (18 + 4096)
    end = echo + 4 * 4096
    bits = ''.join(str(pins[t] >> 16 & 1) for t in range(echo, end, 4))
    assert int(bits, 2).to_bytes(512, 'big') == files['B.bin']
    begin, echo, end = (t - bus['swap'][0] for t in (first, echo, end))
    start, restart, stop = marks
    assert 0 <= begin < start < restart < echo < spans[3][0] < spans[-1][1] < stop < end <= len(live)
    return quiet, live, marks, spans, begin, echo, end


def render():
    quiet, live, marks, spans, begin, echo, end = measurements()
    def x(t):
        return round(78 + 356 * t / len(live), 2)

    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="452" height="224" '
           'viewBox="0 0 452 224" role="img" aria-labelledby="t d">',
           '<title id="t">Lane F returns AD 36 during a live update to lane B</title>',
           '<desc id="d">Both I²C reads on SDA match, including the repeated START. '
           'In the live trial, the 512-byte echo overlaps both reply bytes and STOP. '
           'All wrapper outputs except host UO0 match on every tick.</desc>',
           '<rect width="452" height="224" fill="#f6f9f8"/>',
           '<style>text{font:16px -apple-system,BlinkMacSystemFont,Arial,sans-serif;fill:#172f43}'
           '.head{font-weight:bold}.byte{font:bold 18px monospace}</style>',
           '<rect x="78" y="34" width="356" height="116" fill="white" stroke="#d5e3e0"/>']
    add = svg.append

    def label(px, y, text, anchor='middle', style='', color='#172f43'):
        add(f'<text x="{px}" y="{y}" class="{style}" text-anchor="{anchor}" '
            f'style="fill:{color}">{text}</text>')

    def band(a, b, y, height, fill, text, color, style='head'):
        add(f'<rect x="{x(a)}" y="{y}" width="{x(b)-x(a):.2f}" height="{height}" fill="{fill}"/>')
        label(x((a+b)/2), y + height//2 + 6, text, 'middle', style, color)

    label(14, 56, 'F · SDA', 'start', 'head', '#65711f')
    for j, (a, b, byte) in enumerate(spans):
        band(a, b, 36, 28, '#edf2f4' if j < 3 else '#65711f', f'{byte:02X}',
             '#172f43' if j < 3 else 'white', 'byte')
    add(f'<rect x="{x(echo)}" y="107" width="{x(end)-x(echo):.2f}" height="47" fill="#def0ec"/>')
    for t, name in zip(marks, ['START', 'Repeated START', 'STOP']):
        label(x(t), 23, name)
        add(f'<path d="M{x(t)} 28V148" stroke="#e4c6a1" stroke-width="2"/>')

    for y, name, line in [(86, 'Quiet', quiet), (128, 'Live', live)]:
        label(14, y+6, name, 'start', 'head')
        path = f'M{x(0)} {y+10-20*line[0]}'
        for t in range(1, len(line)):
            if line[t] != line[t-1]:
                path += f'H{x(t)}V{y+10-20*line[t]}'
        add(f'<path d="{path}H{x(len(line))}" fill="none" stroke="#65711f" stroke-width="2"/>')
        for t in marks:
            add(f'<circle cx="{x(t)}" cy="{y}" r="3.2" fill="#ac4e26"/>')

    label(14, 176, 'Host', 'start', 'head', '#007466')
    band(begin, echo, 154, 32, '#def0ec', 'Load B', '#005f54')
    band(echo, end, 154, 32, '#007466', '512-byte echo', 'white')
    label(226, 211, f'23 output bits match for {len(live):,} clocks at 60 MHz')
    return '\n'.join(svg + ['</svg>', ''])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='check docs/live.svg without writing')
    target = ROOT / 'docs/live.svg'
    check = parser.parse_args().check
    result = render().encode()
    if check:
        if target.read_bytes() != result:
            raise SystemExit('Stale docs/live.svg')
        print('Verified docs/live.svg')
    else:
        target.write_bytes(result)
