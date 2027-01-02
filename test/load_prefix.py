# SPDX-License-Identifier: Apache-2.0
"""Check each three-bit host prefix not consumed by the replacement decoder."""
import json
from examples.extensions.run import headers


def load_headers(folder, trace):
    headers(folder,trace)
    rows = json.loads((folder/'calls.json').read_bytes())['calls']
    starts = [r['first'] for r in rows if r['op']=='swap']
    if not starts:
        return
    pins = bytearray(trace.read_bytes())

    def check():
        for start in starts:
            for tick in (start, start+4, start+8):
                if int(pins[7*tick:7*tick+6],16)&(1<<16):
                    raise ValueError(f'unexpected high bit at {tick}')

    check()
    for tick in (starts[0], starts[0]+4, starts[0]+8):
        # Toggle UO0 while preserving the other 23 bits.
        position = 7*tick+1
        old = pins[position]
        v = int(chr(old),16)^1
        pins[position] = ord(format(v,'x'))
        try:
            check()
        except ValueError as e:
            assert str(e)==f'unexpected high bit at {tick}'
        else:
            raise AssertionError('missed a changed load prefix')
        finally:
            pins[position] = old
