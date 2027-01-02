# SPDX-License-Identifier: Apache-2.0
"""Do six replies still line up after routing? Measure the skew at the block boundary."""
from pathlib import Path
import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import case
sys.path.insert(0, str(HERE.parents[1]/'timed'))
from run import digest, generate, inputs, instrument
from edges import _events, inspect, late_reference


def measure(work, kit=None):
    events, clocks = case.schedule(work, case.SEED)
    golden = gzip.decompress((HERE/'pins.hex.gz').read_bytes())
    stim = work/'stim.txt'
    clear, late = late_reference(golden, stim.read_bytes())
    sdf = HERE.parents[1]/'timed/routed.sdf.gz'
    net = HERE.parents[1]/'physical/gates.v'
    if kit:
        models = inputs(kit)
        bench = (HERE.parents[1]/'test/pins.sv').read_text()
        ports = generate(sdf.read_bytes(), net.read_bytes(), models, bench, work)
        assert len(ports) == 24
        (work/'test.sv').write_text(instrument(bench, ports))
        (work/'opts').write_text('+timescale+1ns/1ps\n')
        binary = Path(shutil.which('iverilog')).resolve().parent
        env = dict(os.environ, TMPDIR=str(work))
        if (binary.parent/'lib').is_dir():
            env['OSS_CAD_HOME'] = str(binary.parent)
        for name, cmd in [
            ('compile', [binary/'iverilog', '-g2012', '-gspecify', '-Ttyp', '-DFUNCTIONAL',
                         '-DGL_TEST', '-DSIM', '-s', 'cold', '-o', 'sim', '-f', 'opts',
                         'pdk.v', 'lib.v', net, 'test.sv']),
            ('run', [binary/'vvp', '-N', 'sim']),
        ]:
            with (work/(name+'.log')).open('xb') as log:
                subprocess.run(cmd, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
                               timeout=7200, check=True)
        inputs(kit)
        assert (work/'out.hex').read_bytes() == golden
        assert (work/'late.hex').read_bytes() == late
        raw = (work/'edges.txt').read_bytes()
        with (work/'edges.gz').open('xb') as stream:
            stream.write(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress((HERE/'edges.gz').read_bytes())
    report = inspect(raw, golden, 60, clear)
    ticks = sorted({t+12*w for _, t, w, _ in events})
    assert len(ticks) == 36
    arrivals = {t:[None]*6 for t in ticks}
    prev = int(golden[70:76], 16)
    for t, delay, word in _events(raw):
        if t in arrivals:
            for lane, bit in enumerate(case.LINES):
                if (prev ^ word) & bit:
                    assert arrivals[t][lane] is None and bool(word & bit) == (lane == 5)
                    arrivals[t][lane] = delay
        prev = word
    spreads = [max(row)-min(row) for row in arrivals.values()]
    result = dict(clocks=clocks, stimulus=digest(stim), sdf=digest(sdf), net=digest(net),
                  report=report, arrivals_ps={str(t):v for t,v in arrivals.items()},
                  skew_ps=[min(spreads), max(spreads)])
    if kit:
        (work/'timing.json').write_text(json.dumps(result, indent=2)+'\n')
    if not kit or (HERE/'timing.json').exists():
        assert json.loads((HERE/'timing.json').read_bytes()) == result
        assert gzip.decompress((HERE/'edges.gz').read_bytes()) == raw
    print('36 starts, delay after rise (ps)', arrivals[ticks[0]], 'skew range', result['skew_ps'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--kit', type=Path)
    args = parser.parse_args()
    if bool(args.kit) != bool(args.out):
        parser.error('use --out with --kit')
    if args.kit:
        args.out.mkdir()
        measure(args.out.resolve(), args.kit.resolve())
    else:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp))
