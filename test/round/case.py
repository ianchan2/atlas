# SPDX-License-Identifier: Apache-2.0
"""Replace a sixth device eight times under five active peers in one wrapper boot."""
from array import array
from pathlib import Path
import argparse
import gzip
import json
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT/'test')]
from fixture import Bench, host, join, receive
from bridge import bus
import services
import deadlines
from load_prefix import load_headers
from examples.extensions import run
from peer import cases
from rematch import cases as rematch


def banks(change=None):
    peers = services.source()
    _, (image, _) = join(peers)
    replacements = []
    for i in range(8):
        path = change[1] if change and i == change[0] else HERE/f'{i}.asm'
        src = path.read_text()
        _, (new, _) = join({**peers, 'F': src})
        bank = host.extract_bank('F', image, new)
        assert new == image[:-512] + bank
        replacements.append(bank)
    assert len(set(replacements)) == 8
    return image, replacements


def change(b, bank, index):
    def issue(frame, **expected):
        if bank:
            b.cmd(frame, **expected)
        else:
            b.tick(96)

    def diag(value):
        issue(host.diagnostic('F'))
        issue(host.transaction('F'), snapshot=value)

    def switch():
        issue(host.debug('F', 'pause'))
        diag(5)
        base = len(b)
        if bank:
            b.replace('F', bank)
        else:
            b.tick(32928)
        assert len(b) - base == 32928
        jobs = []
        for n in range(8):
            jobs.extend(services.exchange(b, base + 200 + 4200*n, 16*index + n))
        assert all(t + w <= len(b) for _, t, w in jobs)
        diag(0x35)
        issue(host.debug('F', 'resume'))
        return base, jobs

    def restore():
        issue(host.debug('F', 'pause'))
        diag(0x35)
        issue(host.rollback('F'))
        diag(5)
        issue(host.debug('F', 'resume'))

    return switch, restore


def schedule(folder, live=True, alternate=False, candidate=None):
    b = Bench(60)
    image, changes = banks(candidate)
    b.boot(image)
    for lane in bus.LANES:
        b.cmd(host.service(lane, 5))
    traffic, windows, marks = [], [], []
    for i, bank in enumerate(changes):
        switch, restore = change(b, bank if live else None, i)
        start, jobs = switch()
        traffic.extend(jobs)
        origins = []
        tasks = rematch(i) if alternate else cases(i)
        assert len(tasks) == 8
        for j, task in enumerate(tasks):
            if live:
                ack = b.cmd(host.transaction('F', tx=task['tx']), snapshot=0x800)
            else:
                ack = b.tick(96) + 85
            origin = ack + 100
            origins.append(origin)
            b.tick(3500)
            for side in ('drive', 'reply'):
                for t, n, pad in task[side]:
                    assert 0 <= t < t+n <= 3200 and pad in (3, 5)
                    if side == 'drive':
                        b.overlay(origin+t, n, pad_mask=1 << pad)
                    elif live:
                        marks.append((origin+t, n, pad))
            batch = services.exchange(b, origin, 16*i + 8 + j)
            traffic.extend(batch)
            if live:
                b.cmd(host.transaction('F', pop=True), byte=task['rx'])
                b.cmd(host.transaction('F', pop=True), snapshot=0x800)
            else:
                b.tick(192)
        restore()
        windows.append(dict(load=start, origins=origins))
    for i, lane in enumerate(bus.LANES):
        b.cmd(host.diagnostic(lane))
        b.cmd(host.transaction(lane), snapshot=0xc0+i)
    b.tick(12, enable=False, rst_n=False)
    gold = services.expected(len(b), traffic)
    for start, n, pad in marks:
        for t in range(start, start+n):
            assert b.stim[t] & (1 << pad)
            gold[t] |= 1 << (pad + 8)
    b.save(folder)
    return b, windows, gold


def read(folder, path, gold):
    raw = array('I', (int(x, 16) for x in path.read_bytes().splitlines()))
    bus.check(raw, gold)
    load_headers(folder, path)
    receive(folder, path)
    return raw


def compare(results):
    live, quiet = results['live'], results['quiet']
    assert live['windows'] == quiet['windows']
    assert len(live['stim']) == len(quiet['stim'])
    mask = bus.PEERS
    assert mask.bit_count() == 19
    for a, b in zip(live['stim'], quiet['stim']):
        assert not (a ^ b) & 0x7f8ff
    for t, (a, b) in enumerate(zip(live['pins'], quiet['pins'])):
        if (a ^ b) & mask:
            raise ValueError(f'neighbor changed at {t}')


def validate(result):
    raw, gold = result['pins'], result['gold']
    # Deleting a driven clock or moving a release must fail at the changed sample.
    checked = 0
    for window in result['windows']:
        first = window['origins'][0]
        last = window['origins'][-1] + 3200
        t = next(k for k in range(first, last) if raw[k] & 0x2800)
        bit = raw[t] & 0x2800
        u = next(k for k in range(t, last) if not (raw[k] & bit))
        for pos in (t, u):
            raw[pos] ^= bit
            try:
                bus.check(raw, gold)
            except ValueError as error:
                assert str(error).startswith(f'clock {pos} ')
                checked += 1
            finally:
                raw[pos] ^= bit
    assert checked == 16
    return checked


def exercise(base, model, kit):
    results = {}
    for label in ('live', 'quiet', 'rematch'):
        folder = base/label
        if not folder.exists():
            folder.mkdir()
            b, windows, gold = schedule(folder, label != 'quiet', label == 'rematch')
        else:
            with tempfile.TemporaryDirectory() as tmp:
                b, windows, gold = schedule(Path(tmp), label != 'quiet', label == 'rematch')
                for f in ('stim.txt', 'calls.json'):
                    assert (Path(tmp)/f).read_bytes() == (folder/f).read_bytes()
        saved = HERE/(label+'.hex.gz')
        if model == 'saved':
            path = folder/'out.hex'
            path.write_bytes(gzip.decompress(saved.read_bytes()))
        else:
            binary = Path(shutil.which('iverilog')).resolve().parent
            probe = deadlines.witness(folder) if model == 'rtl' else ROOT/'test/pins.sv'
            path = run.simulate(model, folder, kit, binary, folder/'stim.txt', probe)
        deadlines.check(folder, label, windows, model)
        pins = read(folder, path, gold)
        assert path.read_bytes() == gzip.decompress(saved.read_bytes())
        hashes = {f:run.sha(folder/f) for f in ('calls.json', 'stim.txt')}
        hashes['out.hex'] = run.sha(path)
        results[label] = dict(stim=b.stim, pins=pins, gold=gold, windows=windows,
                              clocks=len(b), hashes=hashes)
        print(model, label, len(b), 'clocks', flush=True)
    compare(results)
    # The alternate peer changes F inputs only. Neighbor activity is unchanged.
    alt = results['rematch']
    assert alt['windows'] == results['live']['windows']
    for raw, ref in zip(alt['pins'], results['quiet']['pins']):
        assert not (raw ^ ref) & bus.PEERS
    altered = validate(results['live'])
    receipt = {k:{item:row[item] for item in ('clocks', 'windows', 'hashes')}
               for k, row in results.items()}
    assert receipt == json.loads((HERE/'receipt.json').read_bytes())
    print('Two sets of 8 changes, 64 results and 640 neighbor replies per set,',
          altered, 'edge faults detected')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kit', type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if bool(args.out) != bool(args.kit):
        parser.error('use --kit and --out together')
    run.verify(ROOT, run.PROFILE['files'])
    if args.kit:
        kit = args.kit.resolve(strict=True)
        run.verify(kit, run.PROFILE['models'])
        args.out.mkdir()
        for model in ('rtl', 'gate'):
            exercise(args.out.resolve(), model, kit)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            exercise(Path(tmp), 'saved', None)


if __name__ == '__main__':
    main()
