# SPDX-License-Identifier: Apache-2.0
"""Boot the learned I2C target and challenge it at the wrapper pins."""
from array import array
from collections import Counter
from pathlib import Path
import argparse
import gzip
import json
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from compiler import compile_table, decode, learn, patch, saved
from fixture import Bench, host, receive
from examples.extensions import run


def controller(b, request, length, speed, overrun):
    """Send address/command bytes and clock in LENGTH bytes. No response data input."""
    low, high, hold = (306, 294, 300) if speed == 100 else (90, 60, 60)
    def line(ticks, scl, sda):
        b.tick(ticks, outside=0xd7 | (scl << 3) | (sda << 5))

    level = 1
    cell = 0
    def bit(v):
        nonlocal level, cell
        before = 1 if v is None else 24
        line(before, 0, level)
        level = 1 if v is None else v
        line(low-before + (cell % 7 if speed == 400 else 0), 0, level)
        line(high + (cell % 5 if speed == 400 else 0), 1, level)
        cell += 1

    start = b.tick(480)
    for idx, frame in enumerate(request):
        if idx:
            line(low, 0, 1)
            line(hold, 1, 1)
        line(hold, 1, 0)
        level = 0
        for byte in frame:
            for k in range(7, -1, -1):
                bit((byte >> k) & 1)
            bit(None)
    for idx in range(length):
        for _ in range(8):
            bit(None)
        bit(int(idx == length-1 and not overrun))
    line(24, 0, level)
    line(low-24, 0, 0)
    line(hold, 1, 0)
    b.tick(480)
    return start, len(b)


def checked_read(runs):
    # Re-serialize the decoded bytes. Compare with all original clock rises,
    # including those preparing a repeated START (1) and STOP (0).
    addr, command, data = decode(runs)
    rises = [i for i in range(1, len(runs))
             if runs[i-1][0] in (0, 2) and runs[i][0] in (1, 3)]
    bits = ''.join(str(runs[i][0] >> 1) for i in rises)
    write = bytes([addr*2])+command if command else b''
    prefix = ''.join(f'{v:08b}0' for v in write) + ('1' if write else '')
    read = ''.join(f'{v:08b}0' for v in bytes([addr*2+1])+data)
    assert bits == prefix + read[:-1] + '10'
    # Remove the first address ACK, including its low-phase setup.
    modified = [list(r) for r in runs]
    for i in (rises[8]-1, rises[8]):
        modified[i][0] ^= 2
    try:
        decode(modified)
    except ValueError as e:
        assert str(e) in ('unsupported command', 'reserved address or ACK sequence')
    else:
        raise AssertionError('accepted capture without address ACK')
    return addr, command, data


def schedule(folder):
    rows = saved()
    assert len({r['file'] for r in rows}) == len(rows) == 20
    assert sum('picks' in r for r in rows) == 11
    table = learn(rows)
    assert len(table) == 11
    source, (image, listing) = compile_table(table)
    (folder/'learned.asm').write_text(source)
    (folder/'image.bin').write_bytes(image)
    print(len(table), 'templates,', listing['banks']['F']['used'], 'F words', flush=True)
    b = Bench(60)
    b.boot(image)
    spans = []
    empty = set()

    def trial(addr, command, data, action, speed=400):
        template = table[addr, command]
        mask = patch(template, data)
        for byte in mask:
            b.cmd(host.transaction('F', tx=byte))
        read = bytes([addr*2+1])
        request = [bytes([addr*2])+command, read] if command else [read]
        if action == 'address':
            request = [bytes([request[0][0] ^ 8])]
        elif action == 'command':
            request = [request[0][:-1] + bytes([command[-1] ^ 128])]
        elif action == 'restart':
            request[-1] = bytes([read[0] ^ 8])
        refuse = action in ('address', 'command', 'restart')
        reply = b'' if refuse else data
        overrun = action == 'overrun'
        lo, hi = controller(b, request, len(reply), speed, overrun)
        spans.append((lo, hi, action, speed, request, reply))
        if overrun:
            b.cmd(host.transaction('F', pop=True), byte=2, error=True)
        else:
            expected = b'\xff'*8 if refuse else (bytes(8-len(template))+data).ljust(8, b'\0')
            for byte in expected:
                b.cmd(host.transaction('F', pop=True), byte=byte)
        empty.add(b.cmd(host.transaction('F', pop=True)))
        if overrun:
            b.cmd(host.service('F', 9))

    # Replay each captured answer once, including the shorter clock read.
    for row in rows:
        for item in row.get('picks', []):
            trial(*checked_read(item['runs']), 'capture', speed=100)
    for (a, cmd), data in sorted(table.items()):
        trial(a, cmd, data, 'address')
        if cmd:
            trial(a, cmd, data, 'command')
            trial(a, cmd, data, 'restart')
        trial(a, cmd, data, 'retimed')
        changed = bytes(v ^ (0xa5+i) for i, v in enumerate(data))
        trial(a, cmd, changed, 'patched')
    # Controller asks for more than the longest reply, then the host recovers.
    key = max(table, key=lambda k: len(table[k]))
    trial(*key, table[key], 'overrun')
    trial(*key, table[key], 'recovered')
    b.tick(12, enable=False, rst_n=False)
    b.save(folder)
    print(len(spans), 'transactions,', len(b), 'ticks', flush=True)
    return b, spans, empty


def check(folder, trace, b, spans, empty):
    from observe import challenge
    run.headers(folder, trace)
    replies = receive(folder, trace)
    assert empty == {r['tick'] for r in replies if r['tick'] in empty and not r['rx_granted']}
    raw = array('I', (int(line, 16) for line in trace.read_bytes().splitlines()))
    assert len(raw) == len(b) and trace.stat().st_size == 7*len(b)
    assert all(v & 0xfedfff == 0xf20000 for v in raw)
    last = 0
    changed = []
    setup = []
    speeds = {100: [], 400: []}
    results = []
    for lo, hi, action, speed, request, reply in spans:
        assert all(not v & 0x2000 for v in raw[last:lo]), ('unexpected drive', last)
        last = hi
        try:
            edges, margin, periods = challenge(b.stim[lo:hi], raw[lo:hi],
                                               request, reply, speed, action == 'overrun')
        except AssertionError as exc:
            raise AssertionError((lo, action, request, reply)) from exc
        changed.extend(edges)
        setup.append(margin)
        speeds[speed].extend(periods)
        results.append(dict(tick=lo, action=action, request=[r.hex() for r in request],
                            reply=reply.hex(), setup=margin, periods=periods))
    assert all(not v & 0x2000 for v in raw[last:])
    (folder/'transactions.json').write_text(json.dumps(results, indent=2)+'\n')
    reads = sum(bool(r['reply']) for r in results)
    actions = Counter(r['action'] for r in results)
    assert actions['overrun'] == 1
    print(actions['capture'], 'source ACK mutations rejected')
    print(reads-1, 'successful reads, 1 overrun,', len(results)-reads, 'refusals,',
          len(results)+reads, 'mutations rejected')
    print('Target changes', min(changed), 'to', max(changed), 'ticks after fall,',
          'minimum setup', min(setup), 'ticks')
    for speed, periods in speeds.items():
        print(speed, 'kHz nominal, measured', min(periods), 'to', max(periods), 'ticks')
    return dict(actions=actions, pin_mutations=len(results)+reads,
                after_fall=[min(changed), max(changed)], min_setup=min(setup),
                period_ticks={str(k): [min(v), max(v)] for k, v in speeds.items()})


def receipt(folder, results, digests):
    return dict(clocks=json.loads((folder/'calls.json').read_bytes())['clocks'],
                windows=run.sha(HERE/'windows.json'),
                transactions=run.sha(folder/'transactions.json'),
                inputs={name: run.sha(folder/name) for name in ('learned.asm', 'image.bin', 'stim.txt', 'calls.json')},
                gate_netlist=run.sha(ROOT/'physical/gates.v'), traces=digests, results=results)


def replay(folder, kit):
    run.verify(ROOT, run.PROFILE['files'])
    plan = schedule(folder)
    expected = json.loads((HERE/'receipt.json').read_bytes())
    reference = gzip.decompress((HERE/'pins.hex.gz').read_bytes())
    if kit:
        run.verify(kit, run.PROFILE['models'])
        icarus = shutil.which('iverilog')
        if not icarus:
            raise SystemExit('Icarus Verilog must be on PATH')
        binary = Path(icarus).resolve().parent
        traces = {}
        for mode in ('rtl', 'gate'):
            print('Simulating', mode, flush=True)
            traces[mode] = run.simulate(mode, folder, kit, binary, folder/'stim.txt')
        run.verify(kit, run.PROFILE['models'])
        run.verify(ROOT, run.PROFILE['files'])
        digests = {mode: run.sha(path) for mode, path in traces.items()}
        assert traces['rtl'].read_bytes() == traces['gate'].read_bytes(), 'models differ'
        trace = traces['gate']
        assert trace.read_bytes() == reference, 'fresh output differs from saved'
    else:
        trace = folder/'pins.hex'
        trace.write_bytes(reference)
        # One saved pin file must match both recorded simulation digests.
        digests = expected['traces']
        assert digests['rtl'] == digests['gate'] == run.sha(trace)
    results = check(folder, trace, *plan)
    record = receipt(folder, results, digests)
    assert record == expected, 'receipt mismatch'
    if kit:
        (folder/'receipt.json').write_text(json.dumps(record, indent=2)+'\n')
    print('PASS', 'fresh RTL and gates match saved pins' if kit else 'saved pins and receipt')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--kit', type=Path, help='pinned IHP libs.ref directory')
    cli.add_argument('--out', type=Path, help='new output directory for fresh simulation')
    args = cli.parse_args()
    if bool(args.kit) != bool(args.out):
        cli.error('use --kit and --out together')
    if args.out:
        folder = args.out.resolve()
        folder.mkdir()
        replay(folder, args.kit.resolve(strict=True))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            replay(Path(tmp), None)


if __name__ == '__main__':
    main()
