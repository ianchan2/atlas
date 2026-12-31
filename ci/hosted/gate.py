"""From repo root: python3 -IB ci/hosted/gate.py FRESH_NL PDK_LIBS_REF NEW_DIR"""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path.cwd()
EXT = ROOT / 'examples/extensions'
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
    subprocess.run(['vvp', '-N', sim], cwd=work, stdout=sys.stderr, check=True)
    return compare(case, work, record)


def main(nl, kit, tmp):
    tmp.mkdir(parents=True)
    profile = replay.PROFILE
    reference = ROOT / 'physical/gates.v'
    replay.verify(ROOT, profile['files'])
    replay.verify(kit, profile['models'])
    assert not nl.samefile(reference), 'provide the newly generated netlist'
    assert nl.read_bytes() == reference.read_bytes(), 'netlist mismatch'
    # The checked-in gates serve only as a reference. Compile the new output once.
    sim = tmp / 'sim'
    (tmp / 'opts').write_text('+timescale+1ns/1ps\n')
    subprocess.run(['iverilog', '-g2012', '-DFUNCTIONAL', '-s', 'cold', '-o', sim,
                    '-DGL_TEST', '-DSIM', '-f', 'opts', *(kit / p for p in profile['models']),
                    nl, ROOT / 'test/pins.sv'], cwd=tmp, stdout=sys.stderr, check=True)
    cases = {name: run_case(name, tmp, sim) for name in ('mixed', 'arbitration')}
    replay.verify(ROOT, profile['files'])
    replay.verify(kit, profile['models'])
    assert replay.sha(nl) == profile['files']['physical/gates.v']
    print(json.dumps(dict(model='fresh functional gates, zero delay', netlist=replay.sha(nl),
                          harness=profile['files']['test/pins.sv'], cases=cases), sort_keys=True))


if __name__ == '__main__':
    main(*(Path(arg).resolve() for arg in sys.argv[1:]))
