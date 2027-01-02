"""Replay six simultaneous range receivers or run the complete wrapper in Icarus."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from fixture import asm
from examples.extensions import run
import draw
import firmware
import models
import observe
import peer


def prepare(folder, seed):
    draw.check()
    run.verify(ROOT, run.PROFILE['files'])
    source = firmware.source()
    image, listing = asm.compile_source(source)
    (folder/'program.asm').write_text(source)
    (folder/'program.bin').write_bytes(image)
    jobs, ticks = peer.schedule(folder, image, seed)
    record = dict(seed=seed, clocks=ticks, words={k: b['used'] for k, b in listing['banks'].items()},
                  draw=draw.FIRST, profile=run.sha(ROOT/'examples/extensions/profile.json'),
                  program=sha256(image).hexdigest(), bench=run.sha(HERE/'pins.sv'),
                  stimulus=run.sha(folder/'stim.txt'), host=run.sha(folder/'calls.json'))
    return record, jobs


def score(folder, paths, jobs, record):
    ticks = record['clocks']
    paths = list(paths)
    assert len({run.sha(p) for p in paths}) == 1, 'captures differ'
    path = paths[0]
    observe.check_inputs(folder, jobs, ticks)
    table = observe.verify(ticks, path, jobs, folder)
    record['mutations'] = observe.challenge(folder, path, jobs, ticks)
    record['accepted'] = sum(row['display'] is not None for row in table)
    record['rejected'] = len(table)-record['accepted']
    record['capture'] = run.sha(path)
    record['samples'] = table
    run.verify(ROOT, run.PROFILE['files'])
    assert run.sha(folder/'stim.txt') == record['stimulus']
    assert run.sha(folder/'calls.json') == record['host']
    return record


def execute(folder, args):
    record, jobs = prepare(folder, args.seed)
    captures = {}
    if args.kit:
        for model in (['rtl'] if args.rtl_only else ['rtl', 'gate']):
            print(f'Simulating {model}', flush=True)
            captures[model] = models.simulate(folder, args.kit, model)
        run.verify(args.kit.resolve(), run.PROFILE['models'])
    else:
        trace = folder/'saved.hex'
        trace.write_bytes(gzip.decompress((HERE/'pins.hex.gz').read_bytes()))
        captures['saved'] = trace
    score(folder, captures.values(), jobs, record)
    hashes = {k: run.sha(p) for k, p in captures.items()}
    result = dict(hashes=hashes, result=record)
    (folder/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    if args.seed is None:
        saved = json.loads((HERE/'result.json').read_bytes())
        assert saved['hashes'] == dict(rtl=record['capture'], gate=record['capture'])
        assert saved['result'] == record, 'changed inputs, trace or decoded measurements'
    if args.show:
        print('Round  Lane   Input bytes                       Host record   Display  Rejection')
        for row in record['samples']:
            display = row['display'] if row['display'] is not None else '-'
            print(f"{row['round']:5}     {row['lane']}   {row['input']:32}  {row['record']:10} "
                  f"{display:>8}  {row['fault'] or ''}")
    print(f"{'+'.join(captures)}, {record['clocks']:,} clocks, 6 lanes, "
          f"{record['accepted']} valid, {record['rejected']} rejected, 54 empty follow-ups, "
          f"{record['mutations']} corruptions detected")
    print(record['capture'])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--kit', type=Path, help='IHP libs.ref, runs RTL and functional gates')
    cli.add_argument('--out', type=Path, help='new directory for simulation')
    cli.add_argument('--seed', help='custom text to vary the sensor data in a fresh run')
    cli.add_argument('--rtl-only', action='store_true', help='skip functional gates in a fresh run')
    cli.add_argument('--show', action='store_true', help='print each input and result')
    args = cli.parse_args()
    if bool(args.kit) != bool(args.out) or ((args.seed is not None or args.rtl_only) and not args.kit):
        cli.error('fresh simulations need both --kit and --out')
    if args.out:
        folder = args.out.resolve()
        folder.mkdir()
        execute(folder, args)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            execute(Path(tmp), args)


if __name__ == '__main__':
    main()
