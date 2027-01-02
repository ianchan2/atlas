# SPDX-License-Identifier: Apache-2.0
"""Observe one I2C read, then answer the next one with the original device gone."""
import argparse
from array import array
from pathlib import Path
import gzip
import json
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT/'test/learn')]
from fixture import Bench, join, receive, host
from examples.extensions import run
import capture
import firmware

SDA = 1 << 5
OE = SDA << 8


def bench(folder):
    # SCL and SDA are physically fanned out to the two input pairs.
    code = (ROOT/'test/pins.sv').read_text()
    before = 'wire [7:0] uio_in=outside & (~uio_oe | uio_out);'
    after = '''wire [7:0] pads=outside & (~uio_oe | uio_out);
    wire [7:0] uio_in={pads[3],pads[5],pads[5:0]};'''
    assert code.count(before) == 1
    path = folder/'wired.sv'
    path.write_text(code.replace(before, after))
    return path


def lessons():
    records = json.loads((ROOT/'test/learn/windows.json').read_bytes())
    for row in records:
        for p in row.get('picks', []):
            address, command, data = capture.decode(p['runs'])
            if not command and len(data) == 1:
                yield row['hz'], p['runs'], address, data[0]


def schedule(folder, lesson):
    source, (image, _) = join(firmware.lanes())
    (folder/'boot.asm').write_text(source)
    b = Bench(60)
    b.boot(image)
    b.cmd(host.route('F', 'C'))
    b.cmd(host.service('C', 1))
    b.cmd(host.service('F', 4))
    start = len(b)
    actions = []
    cache = {}

    def arm():
        b.tick(128)
        b.tick(20, ui=124)
        b.tick(80)

    def wire(scl, sda, duration):
        return b.tick(duration, outside=0xd7 | scl << 3 | sda << 5)

    hz, runs, key, value = lesson
    arm()
    # Use cumulative rounding to preserve the analyzer time base.
    elapsed = ticks = 0
    for state, length in runs:
        elapsed += length
        end = (elapsed*60000000 + hz//2)//hz
        wire(state & 1, state >> 1, end-ticks)
        ticks = end
    assert ticks < 30000
    b.tick(30000 - ticks)
    cache[key] = value
    replay = len(b)

    def read(address, external=None, low=90, high=60, write=False):
        # A real address read is tried without supplying data on a hit.
        assert external is None or address not in cache
        arm()
        hit = cache.get(address) if not write else None
        reply = external if external is not None else hit
        wire(1, 0, high)
        sda = 0
        edges = []
        def bit(level):
            nonlocal sda
            # Leave the wire free from the start of the target's slot.
            hold = 0 if level is None else 18
            edges.append(len(b))
            if hold:
                wire(0, sda, hold)
            sda = 1 if level is None else level
            wire(0, sda, low-hold)
            wire(1, sda, high)
        for digit in f'{2*address + int(not write):08b}':
            bit(int(digit))
        bit(None if external is None else 0)
        if reply is not None:
            for digit in f'{reply:08b}':
                bit(None if external is None else int(digit))
            bit(1)
        edges.append(len(b))
        wire(0, sda, 18)
        wire(0, 0, low-18)
        wire(1, 0, high)
        wire(1, 1, 128)
        actions.append((address, hit, edges))
        if external is not None and len(cache) < 8:
            cache[address] = external

    read(key)
    read(key^1)
    read(key, low=306, high=294)
    read(key, write=True)
    # Learn seven unrelated replies, including the empty-directory sentinel value.
    for a, data in zip((0x41, 0x27, 0x11, 0x34, 0x6b, 0x12, 0x77),
                       (0, 0xff, 0x55, 0xaa, 1, 0x80, 0x7e)):
        read(a, data)
    read(0x52, 0x88)
    read(0x52)
    for addr in reversed(cache):
        read(addr)
    read(key, low=120, high=100)
    b.tick(600)
    last = len(b)
    for lane, status in [('C', 130), ('F', 69)]:
        b.cmd(host.diagnostic(lane))
        b.cmd(host.transaction(lane), snapshot=status)
    b.tick(12, enable=False, rst_n=False)
    b.save(folder)
    return b, start, replay, last, actions


def check(folder, path, schedule):
    b, start, replay, last, actions = schedule
    raw = array('I', (int(x,16) for x in path.read_bytes().splitlines()))
    assert len(raw) == len(b)
    gold = array('I', [0xf20000])*len(b)
    count = 0
    for addr, expected, edges in actions:
        if expected is None:
            continue
        count += 1
        assert len(edges) == 19
        for j, bit in enumerate('0'+f'{expected:08b}', 8):
            assert all(b.stim[k] & SDA for k in range(edges[j],edges[j+1]))
            if bit == '0':
                for t in range(edges[j]+4, edges[j+1]+4):
                    gold[t] |= OE
    for t, (v, expected) in enumerate(zip(raw,gold)):
        if v & 0xfeffff != expected:
            raise ValueError(f'tick {t} saw {v & 0xfeffff:06x}, wanted {expected:06x}')
    run.headers(folder, path)
    receive(folder,path)
    assert count == 11
    assert all((b.stim[t] >> 8) & 7 == 4 for t in range(start,last))
    print('PASS', len(b), 'ticks,', count, 'readbacks,', last-start, 'host-idle ticks', flush=True)
    return raw


def test(folder, model, kit):
    rows, streams = [], []
    for i, lesson in enumerate(lessons()):
        where = folder/str(i)
        where.mkdir()
        plan = schedule(where, lesson)
        wired = bench(where)
        saved = HERE/f'{i}.hex.gz'
        if model == 'saved':
            path = where/'out.hex'
            path.write_bytes(gzip.decompress(saved.read_bytes()))
        else:
            binary = Path(shutil.which('iverilog')).resolve().parent
            path = run.simulate(model, where, kit, binary, where/'stim.txt', wired)
            assert path.read_bytes() == gzip.decompress(saved.read_bytes())
        raw = check(where, path, plan)
        b, start, replay, last, actions = plan
        assert all(not (word & OE) for word in raw[:replay])
        streams.append((raw, b.stim[replay:], replay))
        row = {name:run.sha(where/name) for name in ('stim.txt', 'boot.asm', 'wired.sv', 'calls.json')}
        row.update(clocks=len(raw), trace=run.sha(path), address=lesson[2], data=lesson[3])
        rows.append(row)
    # The second set of observations with the same stimulus must fail the first check.
    assert len(streams) == 2
    (a, req_a, t), (b, req_b, u) = streams
    assert t == u and req_a == req_b and rows[0]['boot.asm'] == rows[1]['boot.asm']
    diff = [i for i, (x, y) in enumerate(zip(a,b)) if x != y]
    assert diff[0] >= t and all(a[i] ^ b[i] == OE for i in diff)
    try:
        check(where, folder/'0'/('out.hex' if model=='saved' else model+'/out.hex'), plan)
    except ValueError as error:
        assert str(error).startswith(f'tick {diff[0]} ')
    else:
        raise AssertionError('wrong lesson accepted')
    record = dict(runs=rows, same_input_from=t, first_change=diff[0], changes=len(diff))
    assert record == json.loads((HERE/'receipt.json').read_bytes())
    print(model, len(diff), 'SDA enable differences, first', diff[0], 'wrong lesson rejected')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--kit', type=Path)
    args = parser.parse_args()
    if bool(args.out) != bool(args.kit):
        parser.error('use --out and --kit together')
    run.verify(ROOT, run.PROFILE['files'])
    if args.kit:
        kit = args.kit.resolve(strict=True)
        run.verify(kit, run.PROFILE['models'])
        args.out.mkdir()
        for mode in ('rtl', 'gate'):
            target = args.out.resolve()/mode
            target.mkdir()
            test(target, mode, kit)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            test(Path(tmp), 'saved', None)


if __name__ == '__main__':
    main()
