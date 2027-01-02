# SPDX-License-Identifier: Apache-2.0
"""Assemble a timing discriminator and matched-rate transponder for every lane."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fixture import join

PINS = [('UI3','UO1'), ('UI5','UO4'), ('UI7','UO6'), ('UI6','UO7'),
        ('UIO1','UO5'), ('UIO3','UIO5')]


def program(i, periods=range(24, 113, 8)):
    lane = 'ABCDEF'[i]
    wire, reply = PINS[i]
    sync = 3 if wire.startswith('UIO') else 2
    code = [f'.lane {lane}', f'WAIT {wire} LOW 64', f'DELAY {periods[0]-5}',
            f'TAKE {wire} MSB 7', 'J1 reject']
    # Test at W+4. An untaken J1 plus the preceding TAKE costs eight
    # clocks. A taken J1 issues the selected block at W+13.
    for w in periods:
        code += [f'TAKE {wire} MSB 7', f'J1 rate{w}']
    code += ['reject:', 'LDX 0', 'RX_X', 'HALT']
    for w in periods:
        decode = 'MSB' if i % 2 == 0 else 'LSB'
        encode = 'LSB' if i % 2 == 0 else 'MSB'
        code += [f'rate{w}:', f'DELAY {3*w//2-13}', f'in{w}:',
                 f'TAKE {wire} {decode} {w-2}', f'LOOP 8 in{w}',
                 f'TEST {wire} HIGH 1', 'X_RX', f'XORI {0x35+29*i}', 'TX_X',
                 f'DELAY {3*w//2-3-sync}', f'PIN {reply} LOW {w}', f'out{w}:',
                 f'SEND {reply} {encode} {w-2}', f'LOOP 8 out{w}', 'X_RX',
                 f'PIN {reply} HIGH {w}', 'HALT']
    return '\n'.join(code)+'\n'


def build():
    return join({lane:program(i) for i,lane in enumerate('ABCDEF')})[:2]


if __name__ == '__main__':
    source, (image, _) = build()
    print(source, end='')
