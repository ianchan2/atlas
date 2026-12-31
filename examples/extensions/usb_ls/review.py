"""Static timing and CRC arithmetic checks, independent of the wrapper runs."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import case


def timing():
    _, (_, report) = case.join({'A': case.firmware()})
    a = report['banks']['A']
    rows, labels = a['rows'], a['labels']
    assert len(rows) == 253

    def paths(pc, until=None):
        # Walk all outgoing successful branches without evaluating any register.
        if pc == until:
            return {0}
        r = rows[pc]
        op, args, cost = r['op'], r['operands'], r['ticks_min']
        if op == '.BAD_COMMAND':
            return set()
        if op == 'RET':
            return {2}
        if op == 'PSTORE':
            return {0}  # Stop at issue on pin release.
        if op == 'CALL':
            assert args[0] == labels['SYNC']
            cost = 2 + sync
        times = set()
        if op in ('JMP', 'J1', 'JXZ'):
            times |= {t+2 for t in paths(args[0], until)}
        if op != 'JMP':
            times |= {t+cost for t in paths(pc+1, until)}
        return times

    sync, = paths(labels['SYNC'])
    assert sync == 480
    assert paths(labels['SAMPLE']) == {17, 77}
    assert paths(labels['BIT']) == {58, 118}  # Plus two for CALL.
    waits = [r['pc'] for r in rows if r['op'] == 'WAIT']
    assert paths(waits[0], waits[1]) == {30 + 36*60}
    calls = [r['pc'] for r in rows if r['op'] == 'CALL' and r['operands'][0] != labels['SYNC']]
    assert len(calls) == 24
    assert [rows[i]['operands'][0] for i in calls] == [labels['SAMPLE']] + [labels['BIT']]*7 + \
           [labels['SAMPLE']] + [labels['BIT']]*15
    assert paths(waits[1], calls[0]) == {30 + 16*60 - 2}
    assert all(paths(c+1, n) == ({46} if i == 7 else {0})
               for i, (c, n) in enumerate(zip(calls, calls[1:])))
    first_tx = next(r['pc'] for r in rows if r['op'] == 'MASK')
    # Two UI pipeline clocks, bit center 30, CRC sampling five clocks later.
    # Last symbol to SE0 -> J = 3 bit times. From there to ACK = 3 more.
    assert paths(calls[-1]+1, first_tx) == {6*60 - (2+30+5+17)}
    assert paths(first_tx) == {19*60}
    print('253 lane words, 60 clocks per symbol, 180 clocks to ACK, 1140 clocks driven')


def arithmetic():
    def residue(data, check):
        # Non-reflected register in the lane. Fold the first octet into the seed.
        r = 0xFFFF ^ (int(f'{data:08b}'[::-1], 2) << 8)
        for bit in [0]*8 + [(check >> i) & 1 for i in range(16)]:
            r = ((r << 1) & 0xFFFF) ^ (0x8005 if (r >> 15) ^ bit else 0)
        return r

    for data in range(256):
        checksum = case.checkbits(case.wire(data, 8), 16)
        assert residue(data, checksum) == 0x800D
        for bit in range(24):
            bad = (checksum << 8 | data) ^ (1 << bit)
            assert residue(bad & 255, bad >> 8) != 0x800D
        for phase in range(2):
            _, packet = case.send('plain', phase, data)
            levels = b''.join(bytes(['0JK'.index(s)])*60 for s in packet)
            assert case.packet_fields(levels, 'data')[:2] == (phase, data)
    print('512 serializer/decoder pairs, 256 good residues, all 6144 single-bit changes detected')


if __name__ == '__main__':
    timing()
    arithmetic()
