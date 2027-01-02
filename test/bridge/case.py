# SPDX-License-Identifier: Apache-2.0
"""Carry one byte across program replacement, a change of protocol and rollback."""
import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT/'test')]
from draw import case as draw
from pace.rates import program
from fixture import Bench, host, join, receive
from load_prefix import load_headers
from interop.transport import simulator
import bus

# The control with no seed and no switch gives the state seen after a reset.
BEFORE = {'live': 0x44, 'stale': 0x41, 'quiet': 0}
PROFILE = draw.profile(draw.SEED, 67, 5)
assert PROFILE == dict(T=96, S=32, check=0x2c, salt=0x5f, input=2, output=1,
                       lsb_in=1, lsb_out=0, gap=10)


def firmware():
    # The first push can precede training by more than 4,096 clocks.
    lanes = {lane: program(i).replace(' LOW 64\n', ' LOW 128\n', 1)
             for i, lane in enumerate(bus.LANES)}
    node = (HERE.parent/'interop/node.asm').read_text()
    node = node.replace('.lane A', '.lane F').replace('UIO0', 'UIO5')
    _, (image, _) = join({**lanes, 'F': node})
    source = draw.lane_source(5, PROFILE)
    banks = {}
    for name, text in [('live', source), ('stale', source.replace('PSTORE 0', 'PSTORE 1'))]:
        _, (new, _) = join({**lanes, 'F': text})
        banks[name] = host.extract_bank('F', image, new)
        assert new == image[:-512] + banks[name]
    changed = [i for i, (x, y) in enumerate(zip(banks['live'], banks['stale'])) if x != y]
    assert len(changed) == 1 and banks['live'][changed[0]] ^ banks['stale'][changed[0]] == 1
    return image, banks


def push_peers(b):
    for lane in bus.LANES:
        b.cmd(host.transaction(lane, tx=0), snapshot=0x800)


def drain(b, jobs):
    for lane, _, _, value in jobs:
        b.cmd(host.transaction(lane, pop=True), byte=value, snapshot=0xc00 | value << 1)
    for lane in bus.LANES:
        b.cmd(host.transaction(lane, pop=True), snapshot=0x800)


def install(b, bank):
    """Keep A–E busy while the host link is occupied by the F image."""
    def control(frame, **expect):
        if bank:
            return b.cmd(frame, **expect)
        # Replace each omitted 18-bit F command with idle clocks.
        return b.tick(96) + 85

    def diagnostic(value):
        control(host.diagnostic('F'))
        control(host.transaction('F'), snapshot=value)

    control(host.debug('F', 'pause'))
    diagnostic(5)
    for _ in range(8):
        push_peers(b)
    start = len(b)
    if bank:
        b.replace('F', bank)
    else:
        b.tick(32928)
    assert len(b) - start == 32928
    jobs = []
    for n in range(8):
        jobs.extend(bus.pace(b, start + 1536 + 4200*n, n))
    assert all(start <= t and t + 22*w <= len(b) for _, t, w, _ in jobs)
    diagnostic(0x35)  # F on bank 1, old bank reserved
    control(host.debug('F', 'resume'))
    drain(b, jobs)

    for n, (x, bad) in enumerate([(0xd2, True), (0x44, False)]):
        if not bad:
            push_peers(b)
        ack = control(host.transaction('F', tx=0), snapshot=0x800)
        t = ack + 144
        b.tick(3450)
        if bank:
            check = x ^ PROFILE['check'] ^ int(bad)
            draw.request(b, 5, t, PROFILE, x, check, draw.draw(draw.SEED, 67, 5, n))
        if not bad:
            anchor = t + 20*PROFILE['T'] + PROFILE['gap']
            batch = bus.pace(b, anchor, 8)
            jobs.extend(batch)
        control(host.transaction('F', pop=True), byte=0x41 if bad else x)
        control(host.transaction('F', pop=True), snapshot=0x800)
    drain(b, batch)
    control(host.debug('F', 'pause'))
    diagnostic(0x35)
    control(host.rollback('F'))
    diagnostic(5)
    control(host.debug('F', 'resume'))
    return jobs, start, anchor


def run_trial(folder, label, model, kit, source):
    folder.mkdir()
    trace = folder/'out.hex'
    saved = HERE/(label+'.hex.gz')
    if model == 'saved':
        trace.write_bytes(gzip.decompress(saved.read_bytes()))
    image, banks = firmware()
    bank = banks.get(label)
    b = Bench(60)
    b.boot(image)
    before = BEFORE[label]
    after = before | 8
    reads = []
    raw = array('I')

    def advance():
        clock(b.stim)
        with trace.open('rb') as f:
            f.seek(7*len(raw))
            data = f.read(7*(len(b)-len(raw)))
        raw.extend(int(x, 16) for x in data.splitlines())
        assert len(raw) == len(b)

    def uart(write=None, *, read=None, align=False):
        # Only the fixture knows the expected values. The C code learns the
        # current byte by sampling a complete CRC-protected reply through UIO5.
        if align:
            push_peers(b)
        request = bus.command(client, write)
        ack = b.cmd(host.transaction('F', tx=0), snapshot=0x800)
        b.tick(10600 if write is not None else 16500)
        reply_start = bus.transfer(b, ack + 128, request)
        if align:
            batch = bus.pace(b, reply_start, 9)
            jobs.extend(batch)
        status = ord('W') if write is not None else ord('R')
        b.cmd(host.transaction('F', pop=True), byte=status)
        b.cmd(host.transaction('F', pop=True), snapshot=0x800)
        if align:
            drain(b, batch)
        advance()
        if read is None:
            bus.send(client, '-\n')
            return request
        observed = bus.decode(raw, reply_start)
        assert observed == bus.datagram(255, 0, read), (label, observed.hex())
        reads.append((reply_start, observed[6]))
        bus.send(client, observed.hex() + '\n')
        return observed[6]

    with bus.driver(source, bool(bank)) as client, simulator(folder, model, kit) as clock:
        if bank:
            uart(0x41)
        else:
            b.tick(10600 + 3*96)
        jobs, start, anchor = install(b, bank)
        advance()
        bus.send(client, 'G')
        value = uart(read=before, align=True)
        sent = uart(value | 8)
        uart(read=after)
        if client:
            assert client.stdout.readline() == f'readback {after:02x}\n'
        b.tick(12, enable=False, rst_n=False)
        advance()

    b.save(folder)
    load_headers(folder, trace)
    receive(folder, trace)
    pulse = (anchor, 0x44 ^ 0x41 ^ PROFILE['salt']) if bank else None
    assert len(jobs) == 50 and len({w for _, _, w, _ in jobs}) == 12
    for i in range(0, 50, 5):
        assert len({w for _, _, w, _ in jobs[i:i+5]}) == 5
    gold = bus.expected(len(b), jobs, pulse, reads)
    bus.check(raw, gold)
    if label == 'live':
        bus.controls(raw, gold, anchor, reads[0][0])
    record = dict(clocks=len(b), install=start, draw=anchor, field_read=reads[0][0],
                  driver_write=sent.hex(), readback=reads[1][1],
                  hashes={name:sha256((folder/name).read_bytes()).hexdigest()
                          for name in ['stim.txt', 'calls.json', 'out.hex']})
    print(f'{model} {label} {len(b)} clocks, read {before:02x}, write {sent.hex()}, '
          f'readback {after:02x}', flush=True)
    return record, raw, b.stim


def compare(results):
    quiet, baseline, inputs = results['quiet']
    assert bus.PEERS.bit_count() == 19
    for label in ('live', 'stale'):
        report, raw, stim = results[label]
        assert len(raw) == len(baseline) == len(stim) == len(inputs)
        assert all(report[k] == quiet[k] for k in ('install', 'draw', 'field_read'))
        assert all((a ^ b) & 0x7f8d7 == 0 for a, b in zip(stim, inputs))
        for t, (a, b) in enumerate(zip(raw, baseline)):
            if (a ^ b) & bus.PEERS:
                raise ValueError(f'{label} peer mismatch at clock {t}')
    # Only the returned UART value reveals the stale slot to the driver.
    live, stale = results['live'][1], results['stale'][1]
    first = next(i for i,(a,b) in enumerate(zip(live, stale)) if (a^b) & 0xfeffff)
    assert first == quiet['field_read'] + 61*bus.BIT
    print(f'19 peer bits match quiet on {len(live)} clocks. First nonserial '
          f'difference between live and stale at {first}.', flush=True)
    return {k:r[0] for k,r in results.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    fresh = parser.add_mutually_exclusive_group()
    fresh.add_argument('--rtl', action='store_true', help='simulate with the lab SRAM')
    fresh.add_argument('--kit', type=Path, help='IHP libs.ref for RTL and functional gates')
    parser.add_argument('--out', type=Path, help='new directory for fresh simulations')
    parser.add_argument('--driver', type=Path, help='directory with pinned TMC-API sources')
    parser.add_argument('--jobs', type=int, default=1, choices=(1, 2), help='simultaneous trials')
    args = parser.parse_args()
    if bool(args.kit or args.rtl) != bool(args.out):
        parser.error('use --out with --rtl or --kit, or omit both to replay')
    kit = args.kit.resolve(strict=True) if args.kit else None
    models = ('rtl', 'gate') if kit else ('rtl',) if args.rtl else ('saved',)
    capture = json.loads((HERE/'capture.json').read_bytes())

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if args.out:
            root = args.out.resolve()
            root.mkdir()
        for model in models:
            folder = root/model
            folder.mkdir()
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                tasks = {label: pool.submit(run_trial, folder/label, label, model, kit, args.driver)
                         for label in BEFORE}
                results = {label: task.result() for label, task in tasks.items()}
            if compare(results) != capture:
                raise ValueError(f'{model} capture mismatch')
            for label in BEFORE:
                archived = gzip.decompress((HERE/(label+'.hex.gz')).read_bytes())
                assert archived == (folder/label/'out.hex').read_bytes()
    print('PASS 50 peer replies per trial, 40 during the install window, '
          'six lanes aligned twice and seven pin controls')
    print('Client', 'Analog Devices TMC-API' if args.driver else 'Python')


if __name__ == '__main__':
    main()
