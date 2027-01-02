# SPDX-License-Identifier: Apache-2.0
"""Try your own program against both peers, without changing the release."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case
from case import ROOT, deadlines


def launch(folder):
    bench = deadlines.witness(folder)
    d = folder/'rtl'
    d.mkdir()
    shutil.copyfile(folder/'stim.txt', d/'stim.txt')
    binary = Path(shutil.which('iverilog')).resolve().parent
    env = dict(os.environ, TMPDIR=str(d))
    if (binary.parent/'lib').is_dir():
        env['OSS_CAD_HOME'] = str(binary.parent)
    subprocess.run([binary/'iverilog', '-g2012', '-DFUNCTIONAL', '-s', 'cold', '-o', 'sim',
                    ROOT/'examples/lab_memory.sv', *sorted((ROOT/'src').glob('*.v')), bench],
                   cwd=d, env=env, check=True)
    subprocess.run([binary/'vvp','-N','./sim'], cwd=d, env=env, check=True)
    return d/'out.hex'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('index', type=int, choices=range(8))
    parser.add_argument('source', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    candidate = (args.index, args.source)
    target = args.out.resolve()
    target.mkdir()
    for alternate in (False, True):
        label = 'rematch' if alternate else 'live'
        d = target/label
        d.mkdir()
        _, windows, gold = case.schedule(d, alternate=alternate, candidate=candidate)
        first = windows[args.index]['origins']
        print('Physical start ticks for your eight jobs', first, flush=True)
        path = launch(d)
        case.read(d, path, gold)
        deadlines.check(d, label, windows, 'candidate')
        print(label, 'PASS including idle polls, output timing and completion windows')


if __name__ == '__main__':
    main()
