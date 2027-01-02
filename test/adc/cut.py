# SPDX-License-Identifier: Apache-2.0
"""Measure the listener's SPI commit boundary at package pins."""
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def sweep(folder, root=ROOT):
    sys.path[:0] = [str(root/'test/adc'), str(root/'tools'), str(root)]
    from case import firmware
    import atlas_host as host

    top = 'tt_um_ianchan2_proto'
    subprocess.run(['verilator', '--cc', '--exe', '--build', '-j', '2',
                    '--top-module', top, '--Mdir', folder/'obj',
                    root/'examples/lab_memory.sv', *sorted((root/'src').glob('*.v')),
                    HERE/'cut.cpp'], cwd=folder, check=True)
    for mode, name in [('first', 'A-first.asm'), ('fixed', 'A.asm')]:
        wire = host.boot_stream(firmware(name)[0])
        bits = ''.join(f'{byte:08b}' for byte in wire)
        boot = folder/'boot'
        boot.write_text(bits+'\n'+host.arm_listener().bits()+'\n')
        subprocess.run([folder/'obj'/('V'+top), boot, mode], check=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d:
        sweep(Path(d))
