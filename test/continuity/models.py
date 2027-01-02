"""Run the supplied wrapper and cell models with a fixed 125 ns bench clock."""
import os
from pathlib import Path
import subprocess

from examples.extensions import run

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def compile_models(kit, binary, work):
    run.verify(kit, run.PROFILE['models'])
    ram = [kit / n for n in run.PROFILE['models'] if 'sg13cmos5l_sram/' in n]
    cells = [kit / n for n in run.PROFILE['models'] if kit / n not in ram]
    rtl = [ROOT / n for n in run.PROFILE['files'] if n.startswith('src/')]
    (work / 'opts').write_text('+timescale+1ns/1ps\n')
    env = dict(os.environ, TMPDIR=str(work))
    if (binary.parent / 'lib').exists():
        env['OSS_CAD_HOME'] = str(binary.parent)
    compiled = {}
    for name, sources in [
        ('rtl', [*ram, *rtl]),
        ('gate', ['-DGL_TEST', '-DSIM', '-f', 'opts', *ram, *cells, ROOT / 'physical/gates.v']),
    ]:
        image = work / (name + '.vvp')
        cmd = [binary / 'iverilog', '-g2012', '-DFUNCTIONAL', '-s', 'cold',
               '-o', image, *sources, HERE / 'pins.sv']
        subprocess.run(cmd, cwd=work, env=env, check=True)
        compiled[name] = image

    def simulate(folder, name):
        with (folder / f'{name}.log').open('xb') as log:
            subprocess.run([binary / 'vvp', '-N', compiled[name]], check=True, cwd=folder,
                           stdout=log, stderr=subprocess.STDOUT, env=env)
        dest = folder / f'{name}.hex'
        (folder / 'out.hex').rename(dest)
        return dest

    return simulate
