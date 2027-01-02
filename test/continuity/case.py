# SPDX-License-Identifier: Apache-2.0
"""Replay a live I2C to HDQ8 to I2C swap, or simulate both wrapper models."""
import argparse
import gzip
import hashlib
from itertools import groupby
import json
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit('Enable Python assertions')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]

from checks import check
from examples.extensions import run
from models import compile_models
from scenario import build, I2C

DEFAULTS = [(0x35, 0xc1), (0x35, 255), (0xca, 0xa5), (0, 255)]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pair_arg(text):
    try:
        seed, mask = [int(field, 0) for field in text.split(',')]
        if 0 <= seed <= 255 and 1 <= mask <= 255:
            return seed, mask
    except ValueError:
        pass
    raise argparse.ArgumentTypeError('expected byte,nonzero_mask such as 0x35,0xc1')


def stimulus(b):
    return ''.join(f'{sum(1 for _ in g)} {x:05x}\n' for x, g in groupby(b.stim)).encode()


def host_inputs(b):
    # Take all ten reset/enable/UI bits for every clock. Exclude sideband
    # client instructions and external UIO, including the two private inputs.
    return bytes((s >> 8) & 255 for s in b.stim) + bytes(s >> 16 & 3 for s in b.stim)


def trial(pairs, out, simulate=None):
    reference = host_inputs(build(DEFAULTS[0])[0])
    profile = ROOT / 'examples/extensions/profile.json'
    records = {}
    receipt = dict(clock_hz=8000000, profile=run.sha(profile), i2c=run.sha(I2C),
                   hdq=run.sha(HERE/'HDQ.asm'), bench=run.sha(HERE/'pins.sv'),
                   netlist=run.PROFILE['files']['physical/gates.v'],
                   serial_inputs=digest(reference), runs=records)
    for pair in [None, *pairs]:
        name = 'control' if pair is None else '%02x-%02x' % pair
        b, *info = build(pair)
        assert pair is None or host_inputs(b) == reference, 'different host inputs'
        stim = stimulus(b)
        path = out / (name + '.hex.gz')
        if simulate:
            d = out / name
            d.mkdir()
            b.save(d)
            assert (d/'stim.txt').read_bytes() == stim
            capture = {}
            for model in ('rtl', 'gate'):
                trace = simulate(d, model)
                capture[model] = run.sha(trace)
                print(name, model, capture[model], flush=True)
            assert (d/'stim.txt').read_bytes() == stim
            data = trace.read_bytes()
            assert (d/'rtl.hex').read_bytes() == data, 'model disagreement'
            path.write_bytes(gzip.compress(data, mtime=0))
        else:
            data = gzip.decompress(path.read_bytes())
            capture = dict(rtl=digest(data), gate=digest(data))
        raw = bytes.fromhex(data.decode('ascii'))
        if pair is None:
            control = raw
        observed = check(b, info, raw, control, pair)
        records[name] = dict(clocks=len(b), stimulus=digest(stim), capture=capture)
        if pair == pairs[0]:
            switches = info[2]
            paused = [resume - pause for pause, _, _, resume in switches.values()]
            queue = [c['close'] for c in b.calls if c['op'] == 'frame'
                     and c['frame']['lane'] == 5 and c['frame']['rw']
                     and (c['frame']['rw'] == 2 or c['byte'] is not None)]
            longest = max(stop - start for start, stop in zip(queue[::2], queue[1::2], strict=True))
            print('F paused clocks', dict(zip(switches, paused)),
                  'longest arm to result', longest, 'clocks')
        if observed:
            seed, final = observed
            print(f'{name}  I2C {seed:02X} after refusal, HDQ {seed:02X} XOR {pair[1]:02X}'
                  f' -> {final:02X}, I2C {final:02X} after rollback', flush=True)
    return receipt


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--kit', type=Path, help='IHP libs.ref')
    cli.add_argument('--bin', type=Path, help='directory containing iverilog and vvp')
    cli.add_argument('--out', type=Path, help='fresh output directory outside the checkout')
    cli.add_argument('--pair', type=pair_arg, action='append', help='override cases, repeatable')
    cli.add_argument('--saved', type=Path, help='replay a previous --out with the same --pair options')
    args = cli.parse_args()
    pairs = args.pair or DEFAULTS
    if len(set(pairs)) != len(pairs):
        cli.error('duplicate input')
    run.verify(ROOT, run.PROFILE['files'])
    if args.out:
        if not args.kit or not args.bin or args.saved:
            cli.error('use --out, --kit and --bin together')
        work = args.out.resolve()
        if work.is_relative_to(ROOT):
            cli.error('choose a fresh directory outside the checkout')
        work.mkdir()
        simulate = compile_models(args.kit.resolve(strict=True), args.bin.resolve(strict=True), work)
        receipt = trial(pairs, work, simulate)
        (work/'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
        if not args.pair:
            assert receipt == json.loads((HERE/'receipt.json').read_bytes()), 'saved run differs'
    else:
        if args.kit or args.bin or args.pair and not args.saved:
            cli.error('use --out for fresh runs or --saved for a custom replay')
        folder = args.saved or HERE
        receipt = trial(pairs, folder)
        assert receipt == json.loads((folder/'receipt.json').read_bytes()), 'receipt mismatch'
    print('PASS  19 peer bits match across', receipt['runs']['control']['clocks'],
          'clocks, 40 UART bytes per run. Six altered traces rejected per live case.')


if __name__ == '__main__':
    main()
