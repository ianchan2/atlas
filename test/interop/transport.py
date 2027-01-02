# SPDX-License-Identifier: Apache-2.0
"""Pipe one complete transfer at a time through the Atlas wrapper and TMC-API."""
from contextlib import contextmanager
from hashlib import sha256
from itertools import groupby
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from examples.extensions.run import PROFILE, verify

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DRIVER = {
    'TMC2209.c': 'e1bc543929225b101aa144e4333e22f892f8692d8a454c76a3e68337ac4ed684',
    'TMC2209.h': 'f456d13caef85fa8836a9220387df2eb9daa8ddae6495165a444751fc24bc13d',
    'TMC2209_HW_Abstraction.h': '130fb106002e0d9311e6e5a4e149f5ca046e8b5752a9342ba39142778a76447f',
}


@contextmanager
def pipe(folder, command):
    env = dict(os.environ, TMPDIR=str(folder))
    with subprocess.Popen(command, cwd=folder, env=env, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            yield proc
            tail, _ = proc.communicate(timeout=10)
            if proc.returncode or tail.strip():
                raise RuntimeError((command[0], proc.returncode, tail))
        finally:
            if proc.poll() is None:
                proc.kill()


@contextmanager
def driver(folder, source):
    if source is None:
        yield None
        return
    # Keep the verified upstream sources and executable in an isolated build.
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        build = Path(tmp)
        for name, digest in DRIVER.items():
            data = (source/name).read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError('unexpected driver source ' + name)
            (build/name).write_bytes(data)
        shutil.copyfile(HERE/'client.c', build/'client.c')
        subprocess.run(['cc', '-std=c11', 'TMC2209.c', 'client.c', '-o', 'client'],
                       check=True, cwd=build)
        with pipe(build, ['./client']) as proc:
            yield proc
            assert proc.stdout.readline() == 'pass\n', 'vendor client failed'


@contextmanager
def simulator(folder, model, kit):
    if model == 'saved':
        yield lambda inputs: None
        return

    if kit:
        verify(kit, PROFILE['models'])
        ram = [kit/p for p in PROFILE['models'] if 'sg13cmos5l_sram/' in p]
    else:
        ram = [ROOT/'examples/lab_memory.sv']
    binary = Path(shutil.which('iverilog') or 'iverilog').resolve(strict=True).parent
    args = [binary/'iverilog', '-g2012', '-DFUNCTIONAL', '-s', 'stream', '-o', 'sim']
    if model == 'gate':
        (folder/'opts').write_text('+timescale+1ns/1ps\n')
        args += ['-DGL_TEST', '-DSIM', '-f', 'opts', *ram]
        args += [kit/p for p in PROFILE['models'] if kit/p not in ram]
        args += [ROOT/'physical/gates.v']
    else:
        args += ram + [ROOT/p for p in PROFILE['files'] if p.startswith('src/')]
    with (folder/'compile.log').open('xb') as log:
        subprocess.run([*args, HERE/'stream.sv'], check=True, cwd=folder,
                       stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ, TMPDIR=str(folder)))

    with pipe(folder, [binary/'vvp', '-N', './sim']) as proc:
        sent = 0

        def advance(inputs):
            nonlocal sent
            for value, rows in groupby(inputs[sent:]):
                proc.stdin.write(f'{sum(1 for _ in rows)} {value:05x}\n')
            proc.stdin.write('0 0\n')
            proc.stdin.flush()
            line = proc.stdout.readline()
            if line != f'samples {len(inputs)}\n':
                raise RuntimeError(f'expected {len(inputs)} samples, saw {line!r}')
            sent = len(inputs)

        yield advance
        proc.stdin.write('-1 0\n')
