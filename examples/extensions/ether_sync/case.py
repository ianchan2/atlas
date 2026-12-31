"""Generate the host schedule and check the independent Ethernet pin record."""
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from fixture import Bench, host, join, receive
from receiver import lanes
from wire import drive, TRIALS


def generate():
    source, (image, _) = join(lanes())
    assert image[:6] == bytes.fromhex('6ad888888100')
    b = Bench(90)
    b.boot(image)
    for src, dst in ('BE', 'EC', 'CD', 'DA'):
        b.cmd(host.route(dst, src))
    b.cmd(host.rate('F', 256))
    b.cmd(host.service('F', 7))
    windows = []
    for kind, peer, _, _ in TRIALS:
        for _ in range(8):
            b.cmd(host.transaction('B', tx=0), snapshot=0x800)
        start = b.tick(12700)
        windows.append((start, len(b)))
        for j in range(8):
            # Only an expectation for the checker. Every host request is identical.
            b.cmd(host.transaction('A', pop=True), byte=peer if kind == 'good' and j == 7 else 0)
    b.cmd(host.service('F', 8))
    b.cmd(host.service('F', 0))
    b.tick(16, enable=False, rst_n=False)
    b.overlay(0, len(b), ui_mask=32, pad_mask=16)
    for i, ((start, _), trial) in enumerate(zip(windows, TRIALS)):
        drive(b, start + 37 + 47*i % 173, trial)
    assert len(b) < 520000
    return source, image, b, windows


def make(folder):
    source, image, b, _ = generate()
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(source)
    (folder/'image.hex').write_text(image.hex()+'\n')
    print(len(b), 'clocks', len(TRIALS), 'requests', 'image', sha256(image).hexdigest())


def check(folder, trace):
    from monitor import decode, require
    source, image, b, windows = generate()
    require((folder/'boot.asm').read_text() == source, 'assembly')
    require((folder/'image.hex').read_text() == image.hex()+'\n', 'image')
    require(json.loads((folder/'calls.json').read_bytes()) == dict(calls=b.calls, clocks=len(b)), 'calls')
    with (folder/'stim.txt').open() as f:
        for value, run in groupby(b.stim):
            require(f.readline() == f'{sum(1 for _ in run)} {value:05x}\n', 'stimulus')
        require(not f.read(), 'trailing stimulus')
    require(trace.stat().st_size == 7*len(b), 'trace size')
    # Low to high bits are TXD, TX_EN, inverted UO4 and the UIO5 enable.
    pins = bytearray()
    for i, raw in enumerate(trace.read_bytes().splitlines()):
        require(re.fullmatch(rb'[0-9a-fA-F]{6}', raw), 'trace word', i)
        v = int(raw, 16)
        require(v & 0xe2dfff == 0xe20000, 'unassigned pin or drive', i)
        pins.append(((v >> 18 & 7) ^ 4) | (v >> 10 & 8))
    rows, pulses = decode(b, windows, pins)
    require(all(ans['accepted'] for ans in receive(folder, trace)), 'host refusal')
    # Require the checker to spot a wrong FCS, an unsolicited pulse on a
    # rejection, and a missing recovered edge during intra-frame drift.
    middle = rows[7][3] + 2592
    mark = next(t for t in range(middle, middle+128) if pins[t] & 4)
    for pos, width, mask, reason in [(rows[0][9]+5175, 9, 1, 'reply or FCS'),
                                     (windows[9][1]-1, 1, 2, 'TX count'),
                                     (mark, 1, 4, 'recovery strobes')]:
        bad = pins.copy()
        for i in range(pos, pos+width):
            bad[i] ^= mask
        try:
            decode(b, windows, bad)
        except ValueError as exc:
            require(exc.args[0] == reason, 'mutation reason', exc)
        else:
            raise ValueError('mutation escaped', reason)
    print('index,kind,peer,rx_start,rx_ticks,min_skew,max_skew,jittered_mids,strobes,tx_start,gap,fcs,best_fixed_errors,accepted')
    for row in rows:
        print(*row, sep=',')
    print('PASS', len(b), 'clocks,', len(rows), 'requests,', sum(bool(r[-1]) for r in rows),
          'replies,', pulses, 'concurrent F pulses, 3 mutations caught')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
