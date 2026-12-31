# SPDX-License-Identifier: Apache-2.0
"""Replay the switch test from cold, suppressing one management frame at a time."""
import argparse
import gzip
import json
import os
import subprocess
import sys
from hashlib import sha256
from itertools import groupby
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from examples.extensions import run

# Zero-based wrapper ticks. Rollback starts partway through its slot.
# name, slot start, CS fall, CS rise, expected close ACK
CASES = [('reject', 259588, 259588, 292502, 0),
         ('install', 355860, 355860, 388774, 1),
         ('rollback', 507396, 523873, 523955, 1)]
SLOT = 32928


def pack(values):
    return ''.join(f'{sum(1 for _ in group)} {v:05x}\n' for v,group in groupby(values))


def command(stim, active, name, fall, rise):
    # Read request bits at STB rises and the returned bits three clocks later.
    edges = [t for t in range(fall,rise) if stim[t] & 256 and not stim[t-1] & 256]
    assert edges == list(range(fall+7, rise-3, 4))
    req = ''.join(str(stim[t] >> 9 & 1) for t in edges)
    if name == 'rollback':
        assert len(req)==18 and int(req,2)==0x39f63
        return
    assert len(req)==8226 and int(req[:18],2)==0x39b43
    bank = req[18:4114]
    assert bank == ''.join(str(int(active[7*(t+3):7*(t+4)],16)>>16&1) for t in edges[4114:8210])
    assert all(a!=b for a,b in zip(bank,req[4114:8210]))
    crc = 0xffff
    for bit in bank:
        crc = ((crc << 1)&65535) ^ (0x1021 if crc>>15 != int(bit) else 0)
    assert crc^0x5ab1 == 0xeb27 and int(req[-16:],2)==(0xeb26 if name=='reject' else 0xeb27)


def control(stim, start, fall, rise):
    end = start + SLOT
    quiet = stim[:end]
    for t in range(start, end):
        assert bool(stim[t] & 0x400) == (not (fall <= t < rise)), t
        quiet[t] = (stim[t] & ~0x700) | 0x400  # UI[2:0] = CS_n, DIN, STB
    assert quiet[:fall] == stim[:fall] and quiet[fall] != stim[fall]
    return pack(quiet)


def compare(active, quiet, name, start, fall, rise, ack):
    end = start + SLOT
    assert len(quiet) == end*7
    assert active[:7*fall] == quiet[:7*fall], (name, 'prefix')
    assert int(active[7*(rise+3):7*(rise+4)], 16) >> 16 & 1 == ack
    delta = 0
    digest = sha256()
    for t in range(start,end):
        a = int(active[7*t:7*t+7], 16)
        b = int(quiet[7*t:7*t+7], 16)
        assert (a ^ b) in (0, 1 << 16), (name, t, hex(a), hex(b))
        delta += a != b
        digest.update((a & 0xfeffff).to_bytes(3, 'big'))
    assert delta, (name, 'no observable host change')
    print(name, 'prefix', fall, 'slot', start, SLOT, 'ACK', ack,
          'UO0 differences', delta, '23-bit SHA256', digest.hexdigest(), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('out', type=Path)
    p.add_argument('--kit', required=True, type=Path)
    p.add_argument('--bin', required=True, type=Path)
    args = p.parse_args()
    kit, binary = args.kit.resolve(strict=True), args.bin.resolve(strict=True)
    run.verify(run.ROOT, run.PROFILE['files'])
    run.verify(kit, run.PROFILE['models'])
    out = args.out.resolve()
    out.mkdir(parents=True)
    case = run.HERE/'switch'
    rec = json.loads((case/'capture/receipt.json').read_bytes())
    run.invoke(case, 'make', out/'input')
    run.verify(out/'input', rec['inputs'])
    src = out/'input/stim.txt'
    stim = [int(v,16) for row in src.read_text().splitlines()
            for count,v in [row.split()] for _ in range(int(count))]
    assert len(stim) == rec['clocks']
    active = run.simulate('rtl', out, kit, binary, src).read_bytes()
    assert len(active) == 7*len(stim)
    assert active == gzip.decompress((case/'capture/pins.hex.gz').read_bytes())
    assert sha256(active).hexdigest() == rec['capture']['rtl'] == rec['capture']['gate']
    print('active RTL matches saved RTL and gates', len(stim), rec['capture']['rtl'], flush=True)

    # Fresh vvp processes share the compiled image, never simulation state.
    def simulate(name, text):
        d = out/name
        d.mkdir()
        (d/'stim.txt').write_text(text)
        env = dict(os.environ, TMPDIR=str(d))
        if (binary.parent/'lib').exists():
            env['OSS_CAD_HOME'] = str(binary.parent)
        with (d/'run.log').open('xb') as log:
            subprocess.run([binary/'vvp','-N',out/'rtl/sim'], cwd=d, env=env,
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        return (d/'out.hex').read_bytes()

    for name,start,fall,rise,ack in CASES:
        command(stim, active, name, fall, rise)
        quiet = simulate(name, control(stim,start,fall,rise))
        compare(active, quiet, name, start, fall, rise, ack)

    # The theorem is about commands as received. Two bit changes preserve
    # parity but change B pause into A pause in the original UART prelude.
    at = 224452
    altered = stim[:225412+SLOT]
    for index in (15, 9):
        first = at + 6 + 4*(17-index)
        for t in range(first,first+4):
            altered[t] ^= 0x200
    for values, word in [(stim, 0x09a03), (altered, 0x01803)]:
        assert sum((values[at+7+4*i] >> 9 & 1) << (17-i) for i in range(18)) == word
    changed = simulate('retarget', pack(altered))
    assert len(changed)==len(altered)*7
    def val(data,t):
        return int(data[7*t:7*t+7],16)
    assert val(active,224537) >> 16 & val(changed,224537) >> 16 & 1
    divergence = next(t for t in range(at,len(altered))
                      if (val(active,t) ^ val(changed,t)) & 0x0e0101)
    print('retarget exposed on A', divergence, hex(val(active,divergence)), hex(val(changed,divergence)))
    run.verify(run.ROOT, run.PROFILE['files'])
    run.verify(kit, run.PROFILE['models'])


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Assertions required')
    main()
