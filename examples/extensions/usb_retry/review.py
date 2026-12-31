"""Small functional model for this program's instructions. No wrapper simulation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case


def execute(rows, lines, toggle):
    """Start at the OUT SOP match, two clocks after the external K edge."""
    pc = x = rx = crc = poly = repeats = 0
    tick = 2
    ret = staged = None
    drive = []
    while tick < 65536:
        r = rows[pc]
        op, a = r['op'], r['operands']
        cost = 1
        pc += 1
        if op in ('WAIT', 'TAKE', 'TEST'):
            pin, flag, n = a
            level = (lines[(tick-2)//60] >> pin) & 1
            if op == 'WAIT':
                limit = tick + 64*n
                while level != flag:
                    tick += 1
                    assert tick < limit
                    level = (lines[(tick-2)//60] >> pin) & 1
            elif op == 'TEST':
                if level != flag:
                    return toggle, (), drive, 2
                cost = n
            else:
                assert flag == 0
                rx = ((rx << 1) | level) & 255
                cost = n
        elif op == 'DELAY':
            cost, = a
        elif op == 'CALL':
            assert ret is None and not repeats
            ret, pc, cost = pc, a[0], 2
        elif op == 'RET':
            assert ret is not None
            pc, ret, cost = ret, None, 2
        elif op == 'LOOP':
            repeats = (repeats or a[0]) - 1
            if repeats:
                pc, cost = a[1], 2
        elif op.startswith('J'):
            assert not repeats
            if {'J1': rx & 1, 'JLAST': staged is not None, 'JXZ': x == 0, 'JMP': True}[op]:
                pc, cost = a[0], 2
        elif op == 'PLOAD':
            assert a == (0,)
            x = toggle
        elif op == 'LDX':
            x, = a
        elif op == 'ADDI':
            x = (x+a[0]) & 255
        elif op == 'XORI':
            x ^= a[0]
        elif op == 'X_XOR_RX':
            x ^= rx
        elif op == 'RX_X':
            rx = x
        elif op == 'X_RX':
            x = rx
        elif op == 'NEXT':
            assert staged is None
            staged, rx = rx, 0
        elif op == 'POLY_HI_X':
            poly = (poly & 255) | (x << 8)
        elif op == 'POLY_LO_X':
            poly = (poly & 0xff00) | x
        elif op == 'CRC_HI_X':
            crc = (crc & 255) | (x << 8)
        elif op == 'CRC_LO_X':
            crc = (crc & 0xff00) | x
        elif op == 'X_CRC_HI':
            x = crc >> 8
        elif op == 'X_CRC_LO':
            x = crc & 255
        elif op == 'CRCP':
            feedback = ((x >> a[0]) ^ (crc >> 15)) & 1
            crc = ((crc << 1) & 0xffff) ^ (poly if feedback else 0)
        elif op == '.BAD_COMMAND':
            return toggle, (), drive, 4
        elif op == 'MASK':
            assert a[:2] == (0, 7) and a[3] == 1
            drive.append((tick, a[2]))
        elif op in ('PSTORE', 'HALT'):
            assert staged is not None and ret is None and not repeats
            if op == 'PSTORE':
                assert a == (0,)
                toggle = x
            drive.append((tick, 1))
            return toggle, (staged, rx), drive, 0
        else:
            raise ValueError(op)
        tick += cost
    raise ValueError('watchdog')


def check_ack(drive, eop):
    # Exact transitions and terminal release, relative to SE0 returning to J.
    symbols = 'KJKJKJKKJJKJJKKK00J'
    wanted = [(eop+180+60*i, 4+'0JK'.index(s)) for i, s in enumerate(symbols)
              if not i or s != symbols[i-1]]
    assert drive == wanted + [(eop+1320, 1)], (drive, wanted)


def review():
    src, _, b, intervals = case.generate()
    rows = case.asm.compile_source(src)[1]['banks']['A']['rows']
    toggle = 0
    for job in case.requests(b, intervals):
        lines = [(v >> 11) & 3 for v in b.stim[job.token:job.eop+1500:60]]
        toggle, pair, drive, fault = execute(rows, lines, toggle)
        assert (toggle, fault) == (job.expected, job.fault), job.name
        if fault:
            assert not pair and not drive, job.name
        else:
            check_ack(drive, job.eop-job.token)
            assert pair == ((job.payload, toggle) if job.decision == 'deliver'
                            else (0, 128 | toggle)), job.name
    print('Software model:', len(rows), 'lane words,', len(intervals), 'scheduled jobs passed')
    good = bad = 0
    for phase in (0, 1):
        for byte in range(256):
            token, data = case.send('', phase, byte)
            prefix = token + 'JJ'
            for expected in (0, 1):
                lines = ['0JK'.index(c) for c in prefix+data]
                toggle, pair, drive, fault = execute(rows, lines, expected)
                assert not fault and toggle == 1-phase
                assert pair == ((byte, toggle) if phase == expected else (0, 128 | expected))
                check_ack(drive, (len(lines)-1)*60)
                good += 1
            if byte in (0, 0x5A, 0xFC, 0xFF):
                payload = case.wire(byte, 8)
                body = payload + case.wire(case.checkbits(payload, 16), 16)
                for k in range(24):
                    damaged = body[:k] + str(1-int(body[k])) + body[k+1:]
                    pkt = case.packet(0x4B if phase else 0xC3, damaged)
                    lines = ['0JK'.index(c) for c in prefix+pkt]
                    for expected in (0, 1):
                        assert execute(rows, lines, expected) == (expected, (), [], 4)
                        bad += 1
    print('Software model:', good, 'valid combinations,', bad, 'single-bit corruptions rejected')


if __name__ == '__main__':
    review()
