"""Model the small subset executed by this lane, starting at A job START.

Run python3 -IB answer/predict.py in the supplied kit. Predictions only.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from fixture import join, asm

SPEC = json.loads((HERE.parent / 'vectors.json').read_text())
WINDOW = SPEC['observation_ticks']
_, (IMAGE, META) = join({'A': (HERE / 'A.asm').read_text()})
WORDS = [asm.decode(int.from_bytes(IMAGE[k:k+2], 'big'))
         for k in range(6, 6 + 2 * META['banks']['A']['used'], 2)]


def predict(name, first, gaps, tag, flip, count):
    incoming = list(map(int, SPEC['request_template_msb'].replace('tttt', f'{tag:04b}')))
    if flip is not None:
        incoming[flip] ^= 1
    # UI synchronization shifts clock and data together by two.
    edges = {}
    edge = first
    for i, sample in enumerate(incoming[:count]):
        edges[edge + 2] = (i % 2, sample)
        last = edge
        edge += gaps[i % len(gaps)]
    # Execute at actual issue ticks. Build the resolved single-driver wire events.
    pc, tick = 0, 2
    rx = tx = x = scratch = 0
    clk = data = 1
    loop = None
    out, changes = [], []
    fault = None
    while tick < WINDOW:
        op, *a = WORDS[pc]
        step, dest = 1, pc + 1
        if op == 'CAP':
            pin, level, sample, edge_only, blocks = a
            assert (pin, sample, edge_only) == (0, 1, 1)
            until = tick + 64 * blocks
            while tick < until and edges.get(tick, (None,))[0] != level:
                tick += 1
            if tick == until:
                fault = 1
                break
            rx = (rx * 2 + edges[tick][1]) & 255
        elif op == 'LOOP':
            repeat, target = a
            if loop is None:
                loop = (pc, repeat - 1)
            assert loop[0] == pc
            if loop[1]:
                dest, step = target, 2
                loop = (pc, loop[1] - 1)
            else:
                loop = None
        elif op in ('JMP', 'JXZ'):
            if op == 'JMP' or x == 0:
                dest, step = a[0], 2
        elif op == 'X_RX':
            x = rx
        elif op == 'RX_X':
            rx = x
        elif op == 'XORI':
            x ^= a[0]
        elif op == 'ANDI':
            x &= a[0]
        elif op == 'LDX':
            x = a[0]
        elif op == 'CRC_LO_X':
            scratch = x
        elif op == 'X_CRC_LO':
            x = scratch
        elif op == 'BYTE':
            tx = a[0]
        elif op == 'TX_X':
            tx = x
        elif op == 'SEND':
            assert a[:2] == [3, 0]  # open-drain UIO0, MSB
            bit = tx >> 7
            tx = (tx << 1) & 255
            if data != bit:
                data = bit
                changes.append([tick, data])
            step = a[2]
        elif op == 'PIN':
            assert a[0] == 0 and a[1] != clk
            clk = a[1]
            out.append([tick, data])
            step = a[2]
        elif op == 'HALT':
            break
        else:
            raise ValueError(op)
        pc, tick = dest, tick + step
    assert tick < WINDOW and clk == data == 1
    # Independent field check. A single tag flip is admissible.
    times = [t for t, _ in out]
    bits = ''.join(str(b) for _, b in out)
    if count < 24:
        assert not out and not changes and fault == 1
    elif flip is not None and not 12 <= flip < 16:
        assert not out and not changes and fault is None and rx == 255
    else:
        observed = tag if flip is None else tag ^ (1 << (15 - flip))
        assert fault is None and rx == observed
        assert times == [last + 18 + 16*i for i in range(24)]
        assert bits == f'{0xF9006F | observed << 8:024b}'
        assert changes == [[t-8, int(bits[i])] for i,t in enumerate(times)
                           if bits[i] != ('1'+bits)[i]]
    return dict(name=name, last_input=last, tx_edges=times, bits=bits,
                tx_data_changes=changes, done=tick,
                byte=rx if fault is None else fault, error=fault is not None)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    trials = [predict(*v) for v in SPEC['trials']]
    for tag in range(16):
        for flip in [None, *range(24)]:
            predict('extra', 64, [14,18,15,17], tag, flip, 24)
        for cut in range(2,24,2):
            predict('extra', 64, [14,18,15,17], tag, None, cut)
    print(json.dumps(dict(words=len(WORDS), trials=trials), indent=2))
