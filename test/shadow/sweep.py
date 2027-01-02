# SPDX-License-Identifier: Apache-2.0
"""Sweep shadow tables with a pin-level I2C controller at 60 MHz."""
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from firmware import lanes
from fixture import bits, host, join


def sweep(folder):
    # The only host traffic is this identical sequence on every boot.
    _, (image, _) = join(lanes())
    wire = [bits(host.boot_stream(image)), host.route('F', 'C').bits(),
            host.service('C', 1).bits(), host.service('F', 4).bits()]
    (folder / 'wire').write_text('\n'.join(wire) + '\n')
    top = 'tt_um_ianchan2_proto'
    subprocess.run(['verilator', '--cc', '--exe', '--build', '-j', '2',
                    '--top-module', top, '--Mdir', folder / 'obj',
                    ROOT / 'examples/lab_memory.sv', *sorted((ROOT / 'src').glob('*.v')),
                    HERE / 'sweep.cpp'], cwd=folder, check=True)
    subprocess.run([folder / 'obj' / ('V' + top), folder / 'wire'], check=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        sweep(Path(temp))
