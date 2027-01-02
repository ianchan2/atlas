"""Simulate the project wrappers with pinned cells."""
import os
from pathlib import Path
import shutil
import subprocess
from examples.extensions import run

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def simulate(folder, kit, model):
    folder = folder.resolve()
    kit = kit.resolve()
    run.verify(kit, run.PROFILE['models'])
    ram = [kit / n for n in run.PROFILE['models'] if 'sg13cmos5l_sram/' in n]
    cells = [kit / n for n in run.PROFILE['models'] if kit / n not in ram]
    if model == 'rtl':
        sources = [*ram, *(ROOT / n for n in run.PROFILE['files'] if n.startswith('src/'))]
    else:
        (folder / 'opts').write_text('+timescale+1ns/1ps\n')
        sources = ['-DGL_TEST', '-DSIM', '-f', 'opts', *ram, *cells, ROOT / 'physical/gates.v']
    binary = Path(shutil.which('iverilog') or 'iverilog').resolve(strict=True).parent
    env = dict(os.environ, TMPDIR=str(folder))
    if (binary.parent / 'lib').exists():
        env['OSS_CAD_HOME'] = str(binary.parent)
    cmd = [binary / 'iverilog', '-g2012', '-DFUNCTIONAL', '-s', 'cold',
           '-o', folder / f'{model}.vvp', *sources, HERE / 'pins.sv']
    subprocess.run(cmd, cwd=folder, env=env, check=True)
    with (folder / f'{model}.log').open('xb') as log:
        subprocess.run([binary / 'vvp', '-N', folder / f'{model}.vvp'], check=True, cwd=folder,
                       stdout=log, stderr=subprocess.STDOUT, env=env)
    target = folder / f'{model}.hex'
    (folder / 'out.hex').rename(target)
    return target
