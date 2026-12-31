"""PS/2 keyboard identification and explicit resend using a 60 MHz host."""
from array import array
from itertools import groupby
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from fixture import Bench, host, join, receive

# A scripted keyboard clocks every byte. TEST failure is a hardware fault.
PLAN = (
    ('tx', 0xee, 'ack'),          # clock provided, physical ACK absent
    ('tx', 0xf2, ''),             # Identify
    ('rx', 0xfa, ''), ('rx', 0xab, ''),
    ('rx', 0x83, 'parity'),
    ('tx', 0xfe, ''), ('rx', 0x83, 'start'),
    ('tx', 0xfe, ''), ('rx', 0x83, 'stop'),
    ('tx', 0xfe, ''), ('rx', 0x83, ''),
)


def build():
    source, (image, report) = join({'F': (HERE/'F.asm').read_text()})
    b = Bench(60)
    b.boot(image)
    windows = []
    for index, (way, value, defect) in enumerate(PLAN):
        first = b.tick(3600)
        b.cmd(host.transaction('F', tx=value if way == 'tx' else 0))
        # Change half-cycle widths between frames. Pull down only on a zero.
        low = (1840, 1910, 1980)[index % 3]
        high = (1900, 1980, 1860)[index % 3]

        def drive(n, clk, data):
            b.tick(n, outside=0xd7 | clk << 3 | data << 5)

        if way == 'tx':
            b.tick(11000)
            for i in range(10):                 # eight data, parity, stop
                drive(low, 0, 1)
                drive(high, 1, 1)
            # Device takes data halfway through the stop high interval.
            ack = int(defect == 'ack')
            b.overlay(len(b)-high//2, high//2, pad_mask=32, outside=ack << 5)
            drive(low, 0, ack)
            drive(640, 1, ack)
        else:
            data = [(value >> i) & 1 for i in range(8)]
            envelope = [0] + data + [1-sum(data)%2, 1]
            if defect:
                envelope[{'start': 0, 'parity': 9, 'stop': 10}[defect]] ^= 1
            b.tick(3400)
            for bit in envelope:
                drive(high//2, 1, bit)
                drive(low, 0, bit)
                drive(high-high//2, 1, bit)
        b.tick(480)
        windows.append((first, len(b)))
        b.cmd(host.transaction('F', pop=True), byte=2 if defect else value, error=bool(defect))
        if defect:
            b.cmd(host.service('F', 9))
    b.tick(12, enable=False, rst_n=False)
    return source, image, report['banks']['F']['used'], b, windows


def changes(line):
    return [i for i in range(1, len(line)) if line[i] != line[i-1]]


def monitor(pads, oe, way, value, defect):
    """Decode both directions on resolved wires. OE is the chip's low drive mask."""
    assert not any(a & ~p for a, p in zip(oe, pads)), 'collision'
    clk = bytes(((p & ~a) >> 3) & 1 for a, p in zip(oe, pads))
    data = bytes(((p & ~a) >> 5) & 1 for a, p in zip(oe, pads))
    assert clk[0] == clk[-1] == data[0] == data[-1] == 1, 'idle'
    edges, flips = changes(clk), changes(data)
    inhibit = 0
    if way == 'tx':
        assert len(edges) == 24, 'clocks'
        on, off = edges[:2]
        edges = edges[2:]
        inhibit = off-on
        assert inhibit >= 6000 and on >= 3000, 'inhibit'
        assert on+6000 <= flips[0] < off and flips[1] > edges[0], 'request'
        assert all(bool(a & 8) == (on <= i < off) for i, a in enumerate(oe)), 'clock owner'
        assert all(p & 32 for p in pads[:edges[19]]), 'early ACK'
        assert not any(oe[edges[19]:]), 'turnaround'
        assert all(any(300 <= tick-fall <= 1500 for fall in edges[:20:2])
                   for tick in flips[1:] if tick < edges[19]), 'setup'
        # Sample data, parity and stop at the ten rising edges.
        frame = [data[off]] + [data[i] for i in edges[1:20:2]]
        ack = [tick for tick in flips if tick >= edges[19]]
        if defect == 'ack':
            assert not ack and data[edges[20]] == 1, 'missing ACK'
        else:
            assert len(ack) == 2 and edges[19] < ack[0] < edges[20] < edges[21] < ack[1], 'ACK'
    else:
        assert not any(oe), 'receive owner'
        assert edges[0] >= 3000, 'spacing'
        for t in flips:
            before = max((edge for edge in edges[1::2] if edge < t), default=0)
            after = min((edge for edge in edges[::2] if edge > t), default=None)
            assert clk[t] and t-before >= 300 and (after is None or 300 <= after-t <= 1500), 'setup'
        frame = [data[i] for i in edges[::2]]
    assert len(edges) == 22, 'clocks'
    assert all(1800 <= y-x <= 3000 for x, y in zip(edges, edges[1:])), 'period'
    assert frame[0] == int(defect == 'start'), 'start'
    assert frame[10] == int(defect != 'stop'), 'stop'
    assert sum(frame[1:10]) % 2 == int(defect != 'parity'), 'parity'
    decoded = int(''.join(map(str, frame[8:0:-1])), 2)
    assert decoded == value, 'byte'
    return edges, inhibit, decoded


def probe(pads, oe, job, edges):
    """One-fault sensitivity checks on copies of a successful exchange."""
    way, value, defect = job

    def reject(peer, drive, reason):
        try:
            monitor(peer, drive, *job)
        except AssertionError as failure:
            assert str(failure) == reason, (reason, str(failure))
        else:
            raise AssertionError(('undetected mutation', reason))

    if job == ('tx', 0xf2, ''):
        reject(bytes(v | 32 for v in pads), oe, 'ACK')
        changed = bytearray(oe)
        changed[edges[9]] ^= 32
        reject(pads, changed, 'setup')
        return 2
    if way == 'rx' and not defect:
        for i, reason in ((0, 'start'), (9, 'parity'), (10, 'stop')):
            lo = edges[2*i] - (edges[2]-edges[1])//2
            hi = edges[2*i+1] + (edges[2]-edges[1])//2
            changed = bytearray(pads)
            changed[lo:hi] = bytes(v ^ 32 for v in pads[lo:hi])
            reject(changed, oe, reason)
        return 3
    return 0


def main():
    source, image, used, b, windows = build()
    folder = Path(sys.argv[2])
    if sys.argv[1] == 'make':
        folder.mkdir()
        b.save(folder)
        (folder/'boot.asm').write_text(source)
        (folder/'image.bin').write_bytes(image)
        print(len(b), used)
        return
    assert sys.argv[1] == 'check'
    assert (folder/'boot.asm').read_text() == source and (folder/'image.bin').read_bytes() == image
    assert json.loads((folder/'calls.json').read_bytes()) == dict(clocks=len(b), calls=b.calls)
    with (folder/'stim.txt').open() as stream:
        for word, run in groupby(b.stim):
            assert stream.readline() == f'{sum(1 for _ in run)} {word:05x}\n'
        assert not stream.read()
    trace = Path(sys.argv[3])
    raw = array('I', (int(line, 16) for line in trace.read_bytes().splitlines()))
    assert len(raw) == len(b) and all(v & 0xfed7ff == 0xf20000 for v in raw), 'other outputs'
    drive = bytes((v >> 8) & 40 for v in raw)
    replies = receive(folder, trace)
    cursor = mutations = result_index = 0
    accepted = []
    print('way byte first_fall last_rise period_ticks inhibit_ticks result')
    for job, (lo, hi) in zip(PLAN, windows):
        assert not any(drive[cursor:lo]), 'idle drive'
        cursor = hi
        pads = bytes(w & 255 for w in b.stim[lo:hi])
        oe = drive[lo:hi]
        edges, inhibit, value = monitor(pads, oe, *job)
        mutations += probe(pads, oe, job, edges)
        way, _, fault = job
        result = replies[result_index+1]
        result_index += 2 + bool(fault)
        if not fault:
            assert result['byte'] == value
            if way == 'rx':
                accepted.append(result['byte'])
        print(way, f'{value:02X}', lo+edges[0], lo+edges[-1], edges[2]-edges[0],
              inhibit, 'fault2-'+fault if fault else 'ok')
    assert not any(drive[cursor:]) and result_index == len(replies)
    assert bytes(accepted).hex() == 'faab83' and mutations == 11
    print('PASS keyboard FA AB 83, four recovered faults,', mutations, 'mutations rejected,',
          len(b), 'ticks,', used, 'words')


if __name__ == '__main__':
    main()
