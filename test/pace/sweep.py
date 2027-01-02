# SPDX-License-Identifier: Apache-2.0
"""Run all byte, rate and strobe combinations against the two-state wrapper."""
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(HERE))
from rates import build
from fixture import host,bits


def sweep(folder):
    _,(image,_)=build()
    (folder/'boot').write_text(bits(host.boot_stream(image))+'\n')
    top='tt_um_ianchan2_proto'
    subprocess.run(['verilator','--cc','--exe','--build','-j','2','--top-module',top,
                    '--Mdir',folder/'obj',ROOT/'examples/lab_memory.sv',
                    *sorted((ROOT/'src').glob('*.v')),HERE/'sweep.cpp'],cwd=folder,check=True)
    subprocess.run([folder/'obj'/('V'+top),folder/'boot'],check=True)


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        sweep(Path(d))
