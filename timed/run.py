"""Run routed propagation experiments on exactly the frozen functional capture inputs."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EXT = ROOT / 'examples/extensions'
SPEED = {'mixed':90, 'live_memory':60}
sys.path.insert(0, str(HERE))
from edges import late_reference
from delays import generate
from observe import instrument


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inputs(kit):
    profile = json.loads((EXT / 'profile.json').read_bytes())
    for base, key in ((ROOT, 'files'), (kit, 'models')):
        for name, expected in profile[key].items():
            if digest(base / name) != expected:
                raise ValueError('Input mismatch at ' + name)
    return [kit / name for name in profile['models']]


def run(args):
    kit = args.kit.resolve(strict=True)
    bin_dir = args.bin.resolve(strict=True)
    out = args.out.resolve()
    out.mkdir(parents=True)
    env = dict(os.environ, TMPDIR=str(out))
    if (bin_dir.parent / 'lib').is_dir():
        env['OSS_CAD_HOME'] = str(bin_dir.parent)

    def invoke(folder, step, *command):
        with (folder / (step + '.log')).open('xb') as log:
            subprocess.run(command, cwd=folder, env=env, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=7200)

    models = inputs(kit)
    gates = ROOT / 'physical/gates.v'
    bench = (ROOT / 'test/pins.sv').read_text()
    ports = generate((HERE/'routed.sdf.gz').read_bytes(), gates.read_bytes(), models, bench, out)
    assert len(ports) == 24
    (out / 'test.sv').write_text(instrument(bench, ports))
    (out / 'opts').write_text('+timescale+1ns/1ps\n')
    invoke(out, 'version', bin_dir / 'iverilog', '-V')
    invoke(out, 'compile', bin_dir / 'iverilog', '-g2012', '-gspecify', '-Ttyp',
           '-DFUNCTIONAL', '-DGL_TEST', '-DSIM', '-s', 'cold', '-o', 'sim',
           '-f', 'opts', 'pdk.v', 'lib.v', gates, 'test.sv')
    print('Compiled delay model', digest(out / 'lib.v'), flush=True)

    def exercise(name):
        folder = out / name
        folder.mkdir()
        script = [sys.executable, '-IB', EXT / name / 'case.py']
        invoke(folder, 'make', *script, 'make', 'input')
        ref = json.loads((EXT / name / 'capture/receipt.json').read_bytes())
        assert {p.name:digest(p) for p in (folder/'input').iterdir()} == ref['inputs']
        stim = folder / 'stim.txt'
        shutil.copyfile(folder / 'input/stim.txt', stim)
        assert {int(row.split()[1], 16) >> 18 for row in stim.read_bytes().splitlines()} == {int(SPEED[name] == 90)}
        print('Starting', name, ref['clocks'], 'clocks', flush=True)
        invoke(folder, 'run', bin_dir / 'vvp', '-N', '../sim')
        assert digest(stim) == ref['inputs']['stim.txt']
        falling = (folder/'out.hex').read_bytes()
        assert sha256(falling).hexdigest() == ref['capture']['gate'] == ref['capture']['rtl']
        _, late = late_reference(falling, stim.read_bytes())
        for trace, pins in [('out.hex',falling), ('late.hex',late)]:
            got = digest(folder / trace)
            print(name, trace, got, flush=True)
            assert (folder / trace).read_bytes() == pins
        invoke(folder, 'check', *script, 'check', 'input', 'out.hex')
        assert digest(folder / 'check.log') == ref['decision']
        return name

    cases = list(SPEED) if args.test == 'both' else [args.test]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for passed in pool.map(exercise, cases):
            print(passed, 'matched falling reference and predicted terminal clear', flush=True)
    inputs(kit)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable Python assertions')
    p = ArgumentParser(description=__doc__)
    p.add_argument('test', choices=[*SPEED,'both'])
    p.add_argument('--kit', required=True, type=Path)
    p.add_argument('--bin', type=Path, default=Path(shutil.which('iverilog') or 'iverilog').parent)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--jobs', choices=(1,2), type=int, default=1)
    run(p.parse_args())
