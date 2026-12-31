"""Build stimuli or replay the separate collection of firmware examples."""
import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
import gzip
import hashlib
import io
from itertools import combinations
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
SETS = {'collection': ('bus7', 'coded7', 'frames7', 'optical7', 'tones7'),
        'set4': ('direct', 'fieldbus', 'peripheral', 'radio')}


def files(name):
    return [ROOT/'examples'/name/(stem + '.py') for stem in SETS[name]]


def select(name):
    """Select one immutable group of inputs per invocation."""
    global NAME, EXAMPLES, EVIDENCE, MODULES, FILES
    NAME = name
    EXAMPLES = ROOT/'examples'/name
    EVIDENCE = ROOT/'evidence'/name
    MODULES = SETS[name]
    FILES = files(name)


select('collection')
sys.path[:0] = [str(ROOT / 'breadth'), str(ROOT / 'guide'), str(ROOT)]
import wires

if not __debug__:
    raise SystemExit('Please enable Python assertions')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sources():
    require(sorted(EXAMPLES.glob('*.py')) == FILES, 'expected exactly ' + ', '.join(MODULES))
    return {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in FILES}


def cards():
    sources()
    result = {}
    for path in FILES:
        for case in wires.programs([path]):
            name = case['name']
            require(name not in result, 'duplicate program ' + name)
            result[name] = (path, case)
    return result


def snapshot(out):
    """Identify the programs, pinned design, complete stimulus and image boundaries."""
    from simulate import sha
    return dict(programs=sources(), design=sha(ROOT / 'evidence/design.json'),
                stimulus=sha(out / 'stim.txt'), boundaries=sha(out / 'boundaries.json'),
                images={p.name: sha(p) for p in sorted(out.glob('image*.asm'))})


def check_lock(out, lock):
    require(lock.read_bytes() == encode(snapshot(out)), 'collection lock mismatch')


def build(out):
    before = sources()
    programs = cards()
    wires.main(out, 'build', FILES)
    require(before == sources(), 'program source changed during build')
    bounds = json.loads((out / 'boundaries.json').read_bytes())
    count = sum(len(case['trials']) for _, case in programs.values())
    print(f'{len(programs)} programs, {count} trials, {len(bounds)} images, '
          f'{bounds[-1][1]:,} stimulus clocks')
    locked = snapshot(out)
    (out / 'lock.json').write_bytes(encode(locked))
    print('Stimulus SHA256', locked['stimulus'])


def encode(obj, compact=False):
    if compact:
        return json.dumps(obj, separators=(',', ':')).encode()
    return (json.dumps(obj, indent=2) + '\n').encode()


def inventory(report, plots):
    """Use observed jobs for counts. A second lane is a role within its example."""
    from example import build as standalone
    programs = cards()
    seen = defaultdict(list)
    for image, row in enumerate(report['images']):
        previous = 0
        for trial in row['trials']:
            require(previous <= trial['start'] < trial['stop'] <= row['clocks'],
                    'overlapping or out-of-bounds observation windows')
            previous = trial['stop']
            seen[trial['name']].append((image, trial))
    require(programs.keys() == plots.keys() == seen.keys(), 'program name mismatch')
    rows = []
    rejected = changed = 0
    for name, (path, case) in programs.items():
        jobs = seen[name]
        paired = 'listener' in case
        trials = case['trials']
        require(len(trials) == len(plots[name]) == len(jobs), 'missing trial for ' + name)
        for (image, job), trial, plot in zip(jobs, trials, plots[name]):
            listener = case['listen_expect'](trial).hex() if paired else None
            require(plot['image'] == image and plot['lane'] == job['lane']
                    and job['receiver'] == plot['listener'] == listener
                    and job['tx'] == plot['tx'] == trial['tx'].hex()
                    and job['decoded'] == plot['decoded'] == trial['expected'].hex()
                    and job['stop'] - job['start'] == plot['ticks'] == trial['ticks']
                    and plot['rate'] == case['clock'], 'trial mismatch for ' + name)
            rejected += job['negative'] == 'rejected'
            changed += job['negative'] == 'changed'
        # Compare observations only for equal queued bytes and different external inputs.
        def changed_input(t, u):
            n = min(t['ticks'], u['ticks'])
            return wires.drive(t)[:n] != wires.drive(u)[:n]

        varies = any(a['tx'] == b['tx'] and a['decoded'] != b['decoded']
                     and changed_input(t, u)
                     for (t, a), (u, b) in combinations(zip(trials, plots[name]), 2))
        standalone_sha = hashlib.sha256(standalone(case)[1]).hexdigest()
        rows.append(dict(name=name, module=path.stem, family=case['family'],
                         trials=len(jobs), image=jobs[0][0], lane=jobs[0][1]['lane'],
                         window_clocks=sum(t['stop'] - t['start'] for _, t in jobs),
                         standalone=standalone_sha, paired=paired,
                         scripted=any(t.get('input') for t in trials),
                         different_output_same_tx=varies))
    clocks = sum(i['clocks'] for i in report['images'])
    count = sum(r['trials'] for r in rows)
    require(len(rows) == report['protocols'] and count == report['jobs'] == rejected + changed
            and clocks == report['clocks'], 'report totals')
    return dict(programs=len(rows), trials=count, images=len(report['images']), clocks=clocks,
                window_clocks=sum(r['window_clocks'] for r in rows),
                distinct_standalone_images=len({r['standalone'] for r in rows}),
                paired=sum(r['paired'] for r in rows),
                paired_trials=sum(r['trials'] for r in rows if r['paired']),
                scripted=sum(r['scripted'] for r in rows),
                both_roles=sum(r['paired'] and r['scripted'] for r in rows),
                different_output_same_tx=sum(r['different_output_same_tx'] for r in rows),
                mutations=dict(rejected=rejected, changed=changed),
                by_module=dict(sorted(Counter(r['module'] for r in rows).items())),
                by_family_label=dict(sorted(Counter(r['family'] for r in rows).items())),
                examples=rows)


def receipt(stim, models, digest):
    from simulate import sha
    return dict(test=NAME, cards=[], stimulus=sha(stim),
                design=sha(ROOT / 'evidence/design.json'),
                capture={kind: digest for kind in models}, programs=sources())


def check_run(folder, work, models, pins, digest):
    """Check both the shared files and the records written after each model."""
    expected = receipt(work / 'stim.txt', models, digest)
    require(json.loads((folder / 'receipt.json').read_bytes()) == expected,
            'incomplete or mismatched receipt in ' + str(folder))
    for idx, kind in enumerate(models):
        per_model = receipt(work / 'stim.txt', models[:idx+1], digest)
        require(json.loads((folder / (kind + '.json')).read_bytes()) == per_model,
                'invalid run record for ' + kind)
        require((folder / kind / 'out.hex').read_bytes() == pins, kind + ' pin mismatch')
        require((folder / kind / 'stim.txt').read_bytes() == (work / 'stim.txt').read_bytes(),
                kind + ' stimulus mismatch')
    require((folder / 'out.hex').read_bytes() == pins, 'run output differs from model')
    for file in ['stim.txt', 'boundaries.json', 'report.json', *sorted(p.name for p in work.glob('*.asm'))]:
        require((folder / file).read_bytes() == (work / file).read_bytes(), 'run mismatch in ' + file)


def replay(work, runs):
    """Rebuild the stimulus and decode every sample before creating any portable file."""
    from pin_table import reconstruct
    from simulate import check, sha
    design = json.loads((ROOT / 'evidence/design.json').read_bytes())
    check(ROOT, design['sources'])
    require(sha(ROOT / 'physical/gates.v') == design['netlist'], 'gate netlist mismatch')
    before = sources()
    with redirect_stdout(io.StringIO()):
        wires.main(work, 'build', FILES)
        if NAME == 'collection':
            sys.path.insert(0, str(ROOT/'test'))
            from check_ebus import check as syn_check
            syn_check(work)
    clocks = json.loads((work / 'boundaries.json').read_bytes())[-1][1]
    if runs:
        rtl, gate = runs[0] / 'rtl/out.hex', runs[-1] / 'gate/out.hex'
        require(not rtl.samefile(gate), 'need separate RTL and gate captures')
        pins = rtl.read_bytes()
        require(pins == gate.read_bytes(), 'gate and RTL differ')
    else:
        with gzip.open(EVIDENCE / 'pins.hex.gz', 'rb') as stream:
            pins = stream.read(clocks * 7 + 1)
    require(len(pins) == clocks * 7 and pins[6::7] == b'\n' * clocks
            and pins.count(b'\n') == clocks and not pins.translate(None, b'0123456789abcdefABCDEF\n'),
            'wrong capture length or invalid hexadecimal samples')
    digest = hashlib.sha256(pins).hexdigest()
    (work / 'out.hex').write_bytes(pins)
    with redirect_stdout(io.StringIO()):
        wires.main(work, 'verify', FILES)
    report = (work / 'report.json').read_bytes()
    plots = reconstruct(work, FILES, include_idle=True)
    counts = inventory(json.loads(report), plots)
    models = ('rtl', 'gate')
    combined = receipt(work / 'stim.txt', models, digest)
    if runs:
        for i, folder in enumerate(runs):
            check_run(folder, work, models if len(runs) == 1 else (models[i],), pins, digest)
    require(before == sources(), 'program source changed during replay')
    data = {'report.json': report, 'receipt.json': encode(combined),
            'counts.json': encode(counts), 'waves.json': encode(plots, compact=True)}
    if runs:
        buffer = io.BytesIO()
        with gzip.GzipFile(filename='', mode='wb', fileobj=buffer, mtime=0) as stream:
            stream.write(pins)
        data['pins.hex.gz'] = buffer.getvalue()
    return data, counts


def process(runs):
    with tempfile.TemporaryDirectory() as tmp:
        data, counts = replay(Path(tmp) / 'replay', runs)
    if runs and not EVIDENCE.exists():
        # Publish the directory together, after all checks pass. Never replace a capture.
        with tempfile.TemporaryDirectory(dir=EVIDENCE.parent) as tmp:
            pending = Path(tmp) / NAME
            pending.mkdir()
            for name, payload in data.items():
                (pending / name).write_bytes(payload)
            pending.rename(EVIDENCE)
    for name, payload in data.items():
        saved = (EVIDENCE / name).read_bytes()
        if name == 'pins.hex.gz':
            # The release seal fixes the distribution bytes. Other zlib
            # versions may produce different encodings of the same samples.
            saved, payload = gzip.decompress(saved), gzip.decompress(payload)
        require(saved == payload, 'evidence mismatch in ' + name)
    print('Matched RTL and functional gates')
    print(json.dumps({k: v for k, v in counts.items() if k != 'examples'}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--set', type=int, choices=(3,4), default=3, help='example set, default 3')
    commands = parser.add_subparsers(dest='command', required=True)
    stimulus = commands.add_parser('build', help='write listings and stimuli in a fresh directory')
    stimulus.add_argument('out', type=Path)
    export = commands.add_parser('export', help='archive verified runs under evidence/')
    export.add_argument('run', type=Path, help='combined run or RTL run directory')
    export.add_argument('gate', nargs='?', type=Path, help='separate gate run directory')
    commands.add_parser('verify', help='replay the archived pins and check all plots and counts')
    args = parser.parse_args()
    select('set4' if args.set==4 else 'collection')
    if args.command == 'build':
        build(args.out)
    elif args.command == 'export':
        process([args.run, args.gate] if args.gate else [args.run])
    else:
        process([])


if __name__ == '__main__':
    main()
