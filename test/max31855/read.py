# SPDX-License-Identifier: Apache-2.0
"""Check an Atlas MAX31855 transaction at every wrapper clock."""
import argparse
import gzip
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from fixture import Bench, asm, host, receive
from examples import pin_lab
from examples.extensions import run


def schedule(folder, words):
    image = asm.assemble((HERE/'max31855.asm').read_text())
    bench = Bench(60)
    bench.boot(image)
    starts = []
    for i, word in enumerate(words):
        # The host provides credits, not the sensor reading.
        for k in range(4):
            ack = bench.cmd(host.transaction('A', tx=(17*i+103*k) % 256))
        start = ack + 3
        starts.append(start)
        bench.tick(820)
        # First data follows CS, subsequent bits follow falling SCK.
        # Alternate early and late arrivals within the digital timing budget.
        changes = [start + 1 + i % 6]
        changes.extend(start + 24*b + 1 + (i+b) % 2 for b in range(1, 32))
        changes.append(start + 769)
        for bit, (at, end) in enumerate(zip(changes, changes[1:])):
            bench.overlay(at, end-at, ui_mask=8, ui=((word >> (31-bit)) & 1) << 3)
        for value in word.to_bytes(4, 'big'):
            bench.cmd(host.transaction('A', pop=True), byte=value)
        bench.cmd(host.transaction('A', pop=True))
    bench.tick(12, enable=False, rst_n=False)
    bench.save(folder)
    return starts


def pins(samples, starts, words):
    # Predict the complete non-host wrapper output independently of assembly.
    window = 0
    for tick, raw in enumerate(samples):
        if window + 1 < len(starts) and tick >= starts[window+1]:
            window += 1
        age = tick - starts[window]
        cs = not (0 <= age < 780)
        sck = 12 <= age < 768 and (age // 12) % 2
        alarm = 781 <= age < 793 and bool(words[window] & 0x10000)
        expected = (0xf0 | int(cs) << 1 | int(sck) << 2 | int(alarm) << 3) << 16
        if raw & 0xfeffff != expected:
            raise ValueError(f'clock {tick}, expected {expected:06x} outside UO0, got {raw:06x}')


def verify(folder, trace, starts, words):
    run.headers(folder, trace)
    replies = receive(folder, trace)
    returned = []
    for i in range(len(words)):
        job = replies[9*i:9*(i+1)]
        assert all(x['tx_granted'] for x in job[:4])
        assert not job[8]['rx_granted'] and not job[8]['error']
        returned.append(bytes(x['byte'] for x in job[4:8]).hex())
    samples = [int(line, 16) for line in trace.read_bytes().splitlines()]
    pins(samples, starts, words)
    # Corrupt CS, a clock, an asserted pulse, a quiet pulse and a pad enable.
    alarm = next(s for s, w in zip(starts, words) if w & 0x10000)
    quiet = next(s for s, w in zip(starts, words) if not w & 0x10000)
    for tick, bit in [(quiet, 17), (quiet+12, 18), (alarm+792, 19),
                      (quiet+781, 19), (quiet+100, 8)]:
        samples[tick] ^= 1 << bit
        try:
            pins(samples, starts, words)
        except ValueError as error:
            assert f'clock {tick},' in str(error)
        else:
            raise AssertionError('missed pin corruption')
        samples[tick] ^= 1 << bit
    (folder/'returned.txt').write_text(''.join(w+'\n' for w in returned))
    print(f'{len(samples)} clocks, {len(words)} reads, {sum(w>>16 & 1 for w in words)} alerts, '
          f'{len(words)} empty follow-ups, 5 pin controls rejected')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--rtl', action='store_true', help='run Icarus with the lab SRAM')
    cli.add_argument('--kit', type=Path, help='run both IHP RTL and functional gates')
    cli.add_argument('--out', type=Path, help='new working directory for fresh simulations')
    args = cli.parse_args()
    if bool(args.rtl or args.kit) != bool(args.out) or (args.rtl and args.kit):
        cli.error('use either --rtl or --kit PATH with --out PATH, or no arguments')
    words = [int(line, 16) for line in (HERE/'words.txt').read_text().splitlines()]
    assert len(words) == 64
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        if args.out:
            folder = args.out.resolve()
            folder.mkdir()
        starts = schedule(folder, words)
        saved = HERE/'trace.hex.gz'
        if args.out:
            binary = Path(shutil.which('iverilog') or 'iverilog').resolve(strict=True).parent
            rtl = pin_lab.simulate(folder, binary, args.kit)
            if args.kit:
                kit = args.kit.resolve(strict=True)
                run.verify(kit, run.PROFILE['models'])
                gate = run.simulate('gate', folder, kit, binary, folder/'stim.txt')
                assert rtl.read_bytes() == gate.read_bytes(), 'gate mismatch'
            verify(folder, rtl, starts, words)
            assert rtl.read_bytes() == gzip.decompress(saved.read_bytes()), 'saved trace mismatch'
        else:
            trace = folder/'out.hex'
            trace.write_bytes(gzip.decompress(saved.read_bytes()))
            verify(folder, trace, starts, words)


if __name__ == '__main__':
    main()
