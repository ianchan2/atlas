"""Fixed host launches. All EEPROM commands and write data come from the bus."""
import json
import sys
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from fixture import Bench, host, join, receive
from monitor import decode

# kHz, exchange, word address, controller data or number of bytes requested.
# In particular no expected read data is passed to the controller.
PLAN = [
    (400, 'read',    1, 1),
    (100, 'write',   1, bytes.fromhex('36 ad')),
    (400, 'read',    0, 4),
    (400, 'partial', 0, bytes.fromhex('b2')),
    (400, 'read',    1, 3),
    (400, 'late',    1, bytes.fromhex('9c 47 01')),
    (100, 'read',    0, 3),
    (400, 'other',   0, b''),
    (400, 'range',   2, b''),
    (400, 'badSr',   0, b''),
    (400, 'write',   1, bytes.fromhex('80 ff 00')),
    (100, 'read',    1, 3),
    (400, 'over',    0, bytes.fromhex('77 b4 6c d3')),
    (400, 'read',    0, 2),
    (400, 'write',   0, bytes.fromhex('7e 81 96')),
    (400, 'read',    1, 4),
]


def controller(b, rate, action, pointer, data, phase):
    low, high, edge = (306, 294, 300) if rate == 100 else (90, 60, 60)
    level = 1
    cell = 0

    def line(n, scl, sda):
        nonlocal level
        b.tick(n, outside=0xd7 | scl << 3 | sda << 5)
        level = sda

    def setup(v):
        delay = 1 if v is None else 24
        line(delay, 0, level)
        line(low - delay, 0, 1 if v is None else v)

    def bit(v):
        nonlocal cell
        setup(v)
        line(high + (cell + phase) % 3, 1, level)
        cell += 1

    def send(byte):
        for i in reversed(range(8)):
            bit(byte >> i & 1)
        bit(None)                       # release for target ACK

    line(edge, 1, 0)                    # START
    send(0xa6 if action == 'other' else 0xa4)
    if action != 'other':
        send(pointer)
        if action in ('read', 'badSr'):
            setup(1)
            line(edge, 1, 1)
            line(edge, 1, 0)            # repeated START
            send(0xa5 if action == 'read' else 0xa7)
            if action == 'read':
                for j in range(data):
                    for _ in range(8):
                        bit(None)
                    bit(int(j == data - 1))
        else:
            for byte in data:
                send(byte)
    setup(0)
    line(1500 if action == 'late' else edge, 1, 0)
    b.tick(1300 if action == 'partial' else 480)  # STOP, then free bus


def build():
    source, (image, listing) = join({'F': (HERE / 'F.asm').read_text()})
    b = Bench(60)
    b.boot(image)
    spans = []
    selector = 0
    for j, (rate, action, pointer, data) in enumerate(PLAN):
        for job in range(5):
            b.cmd(host.transaction('F', job))
        start = b.tick(480)
        controller(b, rate, action, pointer, data, j)
        spans.append((start, len(b)))
        # Only the host reply checker uses these expectations. POP always
        # transmits the same frame, independent of the byte returned.
        fault = 0
        if action == 'other':
            results = [255, 0, 0, 0, 0]
        elif action == 'range':
            results = [255, 0, 0, 0, 0]
        elif action in ('read', 'badSr'):
            results = [pointer, 255, 0, 0, 0]
        elif action == 'write':
            selector ^= 1
            results = [pointer, *data, *([254] if len(data) == 2 else []), selector]
        else:
            fault = 2 if action == 'over' else 1
            results = [pointer, *data[:3]]
        for value in results:
            b.cmd(host.transaction('F', pop=True), byte=value)
        if fault:
            b.cmd(host.transaction('F', pop=True), byte=fault, error=True)
            b.cmd(host.service('F', 10))
            b.cmd(host.service('F', 9))
    b.tick(12, enable=False, rst_n=False)
    return b, source, image, listing['banks']['F']['used'], spans


def main():
    b, source, image, used, spans = build()
    d = Path(sys.argv[2])
    if sys.argv[1] == 'make':
        d.mkdir()
        (d / 'boot.asm').write_text(source)
        (d / 'image.bin').write_bytes(image)
        b.save(d)
        print(len(b), used)
        return
    if sys.argv[1] != 'check':
        raise ValueError('make NEW_DIR or check DIR TRACE')
    assert (d / 'boot.asm').read_text() == source
    assert (d / 'image.bin').read_bytes() == image
    assert json.loads((d / 'calls.json').read_bytes()) == dict(clocks=len(b), calls=b.calls)
    saved = array('I')
    for row in (d / 'stim.txt').read_text().splitlines():
        n, v = row.split()
        saved.extend(array('I', [int(v, 16)]) * int(n))
    assert saved == b.stim
    trace = Path(sys.argv[3])
    pins = array('I', (int(v, 16) for v in trace.read_bytes().splitlines()))
    assert len(pins) == len(b)
    assert all((p & ~0x012000) == 0xf20000 for p in pins)
    receive(d, trace)
    review(b, pins, spans)
    print('PASS', len(b), 'ticks,', used, 'F words,', len(spans), 'transfers')


def expected(page, action, pointer, data):
    """The bus contract has one logical page. No knowledge of physical banks."""
    if action == 'other':
        return [(bytes([0xa6]), '1')]
    header = bytes([0xa4, pointer])
    if action == 'range':
        return [(header, '01')]
    if action == 'badSr':
        return [(header, '00'), (bytes([0xa7]), '1')]
    if action == 'read':
        reply = bytes(page[(pointer + i) % 2] for i in range(data))
        return [(header, '00'), (bytes([0xa5]) + reply, '0' * data + '1')]
    if action == 'write':
        for i, value in enumerate(data):
            page[(pointer + i) % 2] = value
    bits = '0' * (2 + len(data))
    if action == 'over':
        bits = bits[:-1] + '1'
    return [(header + data, bits)]


def compare(summary, wanted):
    actual = summary['messages']
    if [m[0] for m in actual] != [m[0] for m in wanted]:
        raise ValueError('wire bytes', actual, wanted)
    if actual != wanted:
        raise ValueError('ACK/NACK', actual, wanted)


def controls(stim, pins, rate, summary, wanted):
    """Change only the captured target output, preserving host replies."""
    def reject(bad, reason):
        try:
            compare(decode(stim, bad, rate), wanted)
        except ValueError as exc:
            assert exc.args[0] == reason, (exc, reason)
        else:
            raise AssertionError('missed mutation ' + reason)

    def suppress(cell):
        f, _, end = cell
        bad = pins[:]
        for t in range(f + 1, end + 24):
            bad[t] &= ~0x2000
        return bad

    address_ack = summary['cells'][0][8]
    reject(suppress(address_ack), 'ACK/NACK')
    # One-clock pulse entirely within SCL low. Both high-phase samples survive.
    bad = pins[:]
    bad[address_ack[0] + 32] ^= 0x2000
    reject(bad, 'SDA glitch')
    bad = pins[:]
    bad[next(t for t, s in enumerate(stim) if not s & 32)] |= 0x2000
    reject(bad, 'dual drive')
    # Find a 101 sequence in the first read byte and erase its middle zero.
    byte = wanted[1][0][1]
    pos = next(i for i in range(1, 7) if (byte >> (6 - i)) & 7 == 5)
    reject(suppress(summary['cells'][1][9 + pos]), 'wire bytes')


def review(b, pins, spans):
    page = bytearray(2)
    last = 0
    tested = False
    print('kHz action bytes/ACK_bits (0=ACK) period_ticks min_setup target_after_fall STOP_setup page')
    for (lo, hi), (rate, action, pointer, data) in zip(spans, PLAN):
        assert all(not p & 0x2000 for p in pins[last:lo])
        last = hi
        stim, actual = b.stim[lo:hi], pins[lo:hi]
        observed = decode(stim, actual, rate)
        wanted = expected(page, action, pointer, data)
        compare(observed, wanted)
        assert observed['stop'] == (1500 if action == 'late' else 300 if rate == 100 else 60)
        if action == 'read' and not tested and '101' in f'{wanted[1][0][1]:08b}':
            controls(stim, actual, rate, observed, wanted)
            tested = True
        words = ' Sr '.join(x.hex() + '/' + ack for x, ack in observed['messages'])
        print(rate, action, words, observed['period'], observed['setup'],
              observed['target'], observed['stop'], page.hex())
    assert tested and len(spans) == len(PLAN)
    assert all(not p & 0x2000 for p in pins[last:])
    print('Rejected missing ACK, low-phase glitch, dual drive and read-bit corruption')
    print('Drained partial/late/overrun faults 1/1/2, purged, cleared, checked next wire reads')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    main()
