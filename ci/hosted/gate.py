"""From repo root: python3 -IB ci/hosted/gate.py FRESH_NL PDK_LIBS_REF NEW_DIR"""
import gzip
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys

ROOT = Path.cwd()
EXT = ROOT / 'examples/extensions'
BIN = Path(os.environ.get('IVL_BIN', '.'))
sys.path.insert(0, str(EXT))
import run as replay


def compare(case, work, record):
    saved = case / 'capture'
    ticks = record['clocks']
    pins = work / 'out.hex'
    assert pins.stat().st_size == 7 * ticks, 'wrong sample count'
    replay.headers(work, pins)
    verdict = replay.invoke(case, 'check', work, pins)
    assert verdict and verdict == (saved / 'decision.txt').read_bytes(), 'decoder disagreement'
    assert hashlib.sha256(verdict).hexdigest() == record['decision']
    replay.verify(work, record['inputs'])
    with gzip.open(saved / 'pins.hex.gz', 'rb') as ref:
        assert pins.read_bytes() == ref.read(), 'pin mismatch'
    digest = replay.sha(pins)
    assert record['capture'] == {'gate': digest, 'rtl': digest}
    return dict(clocks=ticks, stimulus=record['inputs']['stim.txt'],
                pins=digest, decision=record['decision'])


def run_case(name, tmp, sim):
    case = EXT / name
    record = json.loads((case / 'capture/receipt.json').read_bytes())
    assert record['case'] == name and record['freeze'] == replay.PROFILE['freeze']
    assert record['netlist'] == replay.PROFILE['files']['physical/gates.v']
    assert record['harness'] == replay.PROFILE['files']['test/pins.sv']
    work = tmp / name
    replay.invoke(case, 'make', work)
    replay.verify(work, record['inputs'])
    ticks = sum(int(line.split()[0]) for line in (work / 'stim.txt').read_text().splitlines())
    assert ticks == record['clocks'] == json.loads((work / 'calls.json').read_bytes())['clocks']
    print(f'{name}: checking all {ticks} samples', file=sys.stderr, flush=True)
    try:
        subprocess.run([BIN / 'vvp', '-N', sim], cwd=work, stdout=sys.stderr, check=True)
        return compare(case, work, record)
    except Exception:
        pins = work / 'out.hex'
        actual = pins.read_bytes() if pins.exists() else b''
        saved = gzip.decompress((case / 'capture/pins.hex.gz').read_bytes())
        i = next((n for n, (a, b) in enumerate(zip(actual, saved)) if a != b),
                 min(len(actual), len(saved))) // 7
        if actual != saved:
            print(f'{name}: first differing or missing tick {i}, '
                  f'expected {saved[7*i:7*i+6]!r}, got {actual[7*i:7*i+6]!r}', file=sys.stderr)
        raise


def probe(tmp, sim, negative):
    # Exact prefix from the real fixture, with its fatal X check still active.
    case = EXT / 'mixed'
    source = tmp / 'input'
    replay.invoke(case, 'make', source)
    replay.verify(source, json.loads((case / 'capture/receipt.json').read_bytes())['inputs'])
    prefix = (source / 'stim.txt').read_bytes().splitlines(keepends=True)[:2]
    assert prefix == [b'12 4fcff\n', b'16 7fcff\n']
    (tmp / 'stim.txt').write_bytes(b''.join(prefix))
    proc = subprocess.run([BIN / 'vvp', '-N', sim], cwd=tmp, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    print(proc.stdout, flush=True)
    expected = gzip.decompress((case / 'capture/pins.hex.gz').read_bytes())
    if negative:
        assert proc.returncode and 'pins.sv:36: unknown 12' in proc.stdout
        assert re.search(r'tick=12 CK,D,RB=1[01x]1 delayed=[xz]{3} Q=x pass=1 UO0=x', proc.stdout)
        assert (tmp / 'out.hex').read_bytes() == expected[:12*7]
        print('Negative control reproduced. Undriven cell inputs, unknown reply at release.')
    else:
        proc.check_returncode()
        assert (tmp / 'out.hex').read_bytes() == expected[:28*7]
        assert 'tick=12 CK,D,RB=101 delayed=101 Q=0 pass=1 UO0=0' in proc.stdout
        print('All 28 reference samples matched across reset release.')


def main(source, kit, tmp):
    smoke = source in ('--probe', '--negative12')
    trial = smoke or source == '--reference'
    nl = ROOT / 'physical/gates.v' if trial else Path(source).resolve()
    tmp.mkdir(parents=True)
    profile = replay.PROFILE
    reference = ROOT / 'physical/gates.v'
    replay.verify(ROOT, profile['files'])
    replay.verify(kit, profile['models'])
    assert trial or not nl.samefile(reference), 'provide the newly generated netlist'
    assert nl.read_bytes() == reference.read_bytes(), 'netlist mismatch'
    tops = ['-s', 'observe'] if smoke else []
    extra = [ROOT / 'ci/hosted/observe.sv'] if smoke else []
    sim = tmp / 'sim'
    (tmp / 'opts').write_text('+timescale+1ns/1ps\n')
    subprocess.run([BIN / 'iverilog', '-g2012', '-DFUNCTIONAL', '-s', 'cold', *tops, '-o', sim,
                    '-DGL_TEST', '-DSIM', '-f', 'opts', *(kit / p for p in profile['models']),
                    nl, ROOT / 'test/pins.sv', *extra], cwd=tmp, stdout=sys.stderr, check=True)
    if smoke:
        return probe(tmp, sim, source == '--negative12')
    cases = {name: run_case(name, tmp, sim) for name in ('mixed', 'arbitration')}
    replay.verify(ROOT, profile['files'])
    replay.verify(kit, profile['models'])
    assert replay.sha(nl) == profile['files']['physical/gates.v']
    print(json.dumps(dict(model=('reference' if trial else 'fresh') + ' functional gates, zero delay', netlist=replay.sha(nl),
                          harness=profile['files']['test/pins.sv'], cases=cases), sort_keys=True))


if __name__ == '__main__':
    main(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
