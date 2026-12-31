"""Substitute whole symbols and corrupt EnDat mode bits. Instruction model only."""
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit('Enable Python assertions')
root = Path(__file__).resolve().parents[2]
examples = root/'examples'/'set4'
sys.path.insert(0, str(root/'breadth'))
import firmware as fw
import loopback
cards = fw.programs([examples/'direct.py'])
for c in cards:
    print(c['name'], fw.check(c), 'checks', [sum(not s.endswith(':') for s in c[k].splitlines()) for k in ('asm', 'listener')])
    for t in c['trials']:
        mem = fw.image({'A': c})[1]
        lines = fw.predict(c, t, mem)
        out = bytearray(lines[0])
        print(' trial', t['tx'].hex(), t['expected'].hex(), c['listen_expect'](t).hex(),
              fw.inspect(c,t,lines), loopback.model(c,t,out))
        if c is cards[0]:
            # Flip bit zero and its parity while preserving differential coding.
            i = 5 + 24*500 + 250
            for j in range(i, i+8*500):
                out[j] ^= 1
            reason = 'SIG header or XOR check'
        if c is cards[1]:
            # Start of data octet. Replace entire symbol by legal code 22.
            i = 3+276*80
            out[i:i+480] = b''.join(bytes([v])*80 for v in [0,1,0,1,1,0])
            reason = 'block CRC'
        if c is cards[2]:
            for i in range(188,204):
                out[i] ^= 1
            reason = 'position CRC'
            for i in range(6):
                x = fw.drive(t)
                for k in range(35+16*i,51+16*i):
                    x[k] ^= 1
                edges = [(k,b) for k,b in enumerate(x) if b != (x[k-1] if k else 1)]
                try:
                    fw.predict(c,dict(t,input=edges),mem)
                except ValueError as e:
                    assert str(e) == 'input test fault', e
                else:
                    raise ValueError('bad mode accepted')
        if c is cards[3]:
            # Toggle block number and PCB parity. Replay with correct pulse suppression.
            bits = [1-out[23+j*236+150] for j in range(1,29)]
            bits[0] ^= 1
            bits[8] ^= 1
            prev = 0
            for j,b in enumerate(bits,1):
                i = 23+j*236
                out[i:i+236] = bytes([1])*236
                if b or not prev:
                    edge = i+118*b
                    out[edge:edge+64] = bytes(64)
                prev = b
            reason = 'CRC-A'
        try:
            fw.read_lines(c,(bytes(out),)+lines[1:])
        except ValueError as e:
            assert str(e) == reason,e
        else:
            raise ValueError('stale check accepted')
        try:
            loopback.model(c,t,out)
        except ValueError as e:
            assert e.args[0][0] == 'result', e
            print(' rejected',reason,'B returns',e.args[0][1].hex())
        else:
            raise ValueError('changed signal undetected on B')
