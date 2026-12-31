"""Pin-only 6AD8 replacement with all five independent edge services active."""
from binascii import crc_hqx
import hashlib
import itertools
from pathlib import Path
import sys

sys.path.insert(0, str(Path('tools').resolve()))
from atlas_asm import compile_source

LANES = 'ABCDE'
IDLE = 0xf20000
PINS = 0xfeffff  # all outputs and enables except the host reply
RUN = 0x70000
TRANSFER = 5 + (18 + 4096 + 4096 + 16) * 4 + 3 + 10
LEAD, SPAN = 1200, 41000
TRIG = ('UI3', 'UI5', 'UI7', 'UI6', 'UIO1')
INPUT = (11, 13, 15, 14, 1)  # positions in pins.sv stimulus
OUT = (1, 4, 6, 7, 5)
OD = (0, 4, 6, 2, None)
HOLD = (173, 179, 181, 187, 191)
LATENCY = (2, 2, 2, 2, 3)
# External STB rises at the first write, halfway, first verify, halfway, and first tag.
LAND = tuple(6 + 4*(18+j) for j in (0, 2048, 4096, 6144, 8192))


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def layout(i, shifted=False):
    fall = 11 + 9*i
    issue = fall + LATENCY[i] + 4
    target = LEAD + LAND[i]
    # Finish the first train before the independent WAIT input arrives.
    rounds = (target - issue - 300) // (4 * HOLD[i])
    rise = target - LATENCY[i] - 1 + ((17 + 2*i) if shifted else 0)
    restart = rise + LATENCY[i] + 1
    stop = restart + 4 * (51-rounds) * HOLD[i]
    wait = restart - issue - rounds * 4 * HOLD[i]
    need(1 <= rounds < 51 and 1 <= wait <= 16384, ('WAIT budget', i, wait))
    need(issue < 100 < LEAD and LEAD + TRANSFER + 900 < stop < SPAN-60,
         ('peer duration', i, issue, stop))
    return fall, issue, rounds, rise, restart, stop


def source(inverted):
    lines = []
    for i, name in enumerate(LANES):
        h, pin = HOLD[i], OUT[i]
        rounds = layout(i)[2]
        def secondary(level):
            return f'PIN UIO{OD[i]} {level} {h}' if OD[i] is not None else f'DELAY {h}'
        pattern = [f'PIN UO{pin} LOW {h}', secondary('LOW'),
                   f'PIN UO{pin} HIGH {h}', secondary('HIGH')]
        lines += [f'.lane {name} 1'] + pattern * rounds
        lines += [f'WAIT {TRIG[i]} HIGH 256'] + pattern * (51-rounds) + ['HALT']
    lines += ['.lane F 1', 'X_PAYLOAD', f'XORI {255 if inverted else 0}',
              'RX_X', 'TX_X', 'PIN UIO3 LOW 4']
    lines += ['SEND UIO5 MSB 4'] * 8 + ['PIN UIO5 HIGH 1', 'PIN UIO3 HIGH 1', 'HALT']
    return '\n'.join(lines) + '\n'


def images():
    old, new = [compile_source(source(mode))[0] for mode in (False, True)]
    need(len(old) == len(new) == 3078 and old[:6] == bytes.fromhex('6ad811111100'), 'boot header')
    diffs = [j for j, (a,b) in enumerate(zip(old,new)) if a != b]
    need(diffs == [6+512*5+3] and old[diffs[0]] == 0 and new[diffs[0]] == 255,
         'only F XORI immediate should change')
    return old, new[-512:]


def bits(raw):
    return ''.join(f'{x:08b}' for x in raw)


def encoded(lane, rw, ext, op, data):
    word = lane<<15 | rw<<13 | ext<<12 | op<<10 | data<<1 | 1
    return f"{word | ((bin(word).count('1') & 1) << 9):018b}"


class Run:
    def __init__(self):
        self.inputs, self.frames, self.echo, self.windows, self.jobs = [], [], [], {}, []
        self.phase = 0

    def put(self, n, ui=0xfc, ctrl=RUN):
        need(n >= 0, ('schedule overlap', n))
        tick = len(self.inputs)
        self.inputs.extend([ctrl | (ui << 8) | 0xff] * n)
        return tick

    def wire(self, stream):
        self.put(5, 0xf8)
        first = len(self.inputs) + 4
        for bit in stream:
            d = 0xf8 | (int(bit)<<1)
            self.put(1, d)
            self.put(2, d|1)
            self.put(1, d)
        self.put(3, 0xf8)
        return first, self.put(10)+3

    def command(self, lane, op, data, *, rw=0, ext=1, expected=None, body=''):
        prefix = encoded(lane, rw, ext, op, data)
        t, ack = self.wire(prefix + body)
        self.frames.append((t, ack, prefix, self.phase, expected))
        if rw or ext or op:
            self.phase ^= 1
        return t, ack

    def status(self, i, flags):
        self.command(7, 3, 0xd0+i)
        self.command(5, 0, 0, ext=0, expected=flags|i)

    def challenge(self, expected):
        self.command(5, 0, 0x96, rw=2, ext=0, expected=0x800)
        _, step = self.command(5, 2, 2)
        self.jobs.append((step+6, expected))
        self.put(50)
        self.command(5, 0, 0, ext=0, rw=1, expected=0xc00|(expected<<1))

    def peers(self, name):
        base = self.put(100)
        for i in range(5):
            self.status(i, 0xc8)   # source, sink, BUSY, no overflow/pending/fault
        self.put(base+LEAD-len(self.inputs))
        if name == 'replacement':
            data = bits(self.replacement)
            body = data + bits(bytes(x^255 for x in self.replacement)) + f'{0x5ab5 ^ crc_hqx(self.replacement,0xffff):016b}'
            t, ack = self.command(7, 2, 0xa5, body=body)
            self.echo.append((t+4*(18+4096), data, ack))
        else:
            self.put(TRANSFER)
        need(len(self.inputs) == base+LEAD+TRANSFER, 'transaction length')
        for i in range(5):
            self.status(i, 0xc8)
        self.put(base+SPAN-len(self.inputs))
        self.windows[name] = base
        # Peer stimuli are applied independently of host CS, DIN and STB.
        for i in range(5):
            fall, _, _, rise, _, _ = layout(i, name == 'delayed')
            for k in range(base+fall, base+rise):
                self.inputs[k] &= ~(1 << INPUT[i])
        for i in range(5):
            self.status(i, 0xc0)   # completed, no fault

    def build(self):
        self.original, self.replacement = images()
        self.put(10, ctrl=0x40000)
        self.put(12)
        data = bits(self.original)
        t, ack = self.wire(data + bits(bytes(x^255 for x in self.original)) + f'{0x5ad0 ^ crc_hqx(self.original,0xffff):016b}')
        self.echo.append((t+4*len(data), data, ack))
        self.command(5, 2, 1)
        self.challenge(0x96)
        for i in range(5):
            self.command(i, 3, 5)   # falling-edge source and local sink
        for name in ('quiet', 'delayed', 'replacement'):
            self.peers(name)
        self.status(5, 0x30)
        self.challenge(0x69)
        for i in range(5):
            self.command(i, 3, 8)
            self.command(i, 3, 0)
            self.status(i, 0)
        self.put(10, ctrl=0x40000)
        a, b = (self.windows[n] for n in ('quiet','replacement'))
        for k in range(SPAN):
            x, y = self.inputs[a+k], self.inputs[b+k]
            need(not ((x^y) & ~0x700), ('peer input mismatch',k))
            if LEAD <= k < LEAD+TRANSFER:
                need((x & 0x700)==0x400, ('reference host activity', k))
            else:
                need(x==y, ('control differs outside transfer', k))
        return self

    def packed(self):
        return ''.join(f'{sum(1 for _ in group)} {v:05x}\n'
                       for v,group in itertools.groupby(self.inputs)).encode()

    def golden(self):
        expected = [IDLE] * len(self.inputs)
        for name, base in self.windows.items():
            for i in range(5):
                _, issue, n, _, restart, _ = layout(i, name=='delayed')
                h = HOLD[i]
                for start, count in ((issue,n), (restart,51-n)):
                    for j in range(count):
                        t = base+start+j*4*h
                        for k in range(2*h):
                            expected[t+k] &= ~(1 << (16+OUT[i]))
                            if OD[i] is not None:
                                expected[t+h+k] |= 1 << (8+OD[i])
        for t, byte in self.jobs:
            for j in range(37):
                expected[t+j] |= 1<<11
                if 4 <= j < 36 and not (byte & (128 >> ((j-4)//4))):
                    expected[t+j] |= 1<<13
        return expected

    def check_host(self, rows):
        replies = ''.join(str((x>>16)&1) for x in rows)
        for start, data, ack in self.echo:
            actual = replies[start:start+4*len(data):4]
            if actual != data:
                j = next(k for k in range(len(data)) if actual[k] != data[k])
                raise ValueError(('readback mismatch', start+4*j, j//16, 15-j%16))
            need(replies[ack:ack+4] == '1111', ('image ACK', ack))
        for start, ack, prefix, phase, want in self.frames:
            raw = replies[start:start+72:4]
            need(raw[:3] == '000' and int(raw[3]) == phase and raw.count('1')%2 == 0,
                 ('phase/parity', prefix, start, raw))
            need(replies[ack:ack+4] == '1111', ('command ACK', ack, prefix))
            if want is not None:
                need(int(raw[5:],2) == want, ('payload', ack, hex(want), raw))

    def check_peers(self, rows):
        anchors = [(name, self.windows[name]) for name in ('quiet','delayed','replacement')]
        for name, base in anchors:
            for i in range(5):
                _, issue, _, _, restart, _ = layout(i, name == 'delayed')
                bit = 1 << (16 + OUT[i])
                for edge in (issue, restart):
                    t = base + edge
                    need(rows[t-1] & bit and not (rows[t] & bit), ('edge', name, LANES[i], t))
                if name == 'replacement':
                    strobe = self.inputs[base+restart] >> 8
                    need(strobe & 5 == 1 and not (self.inputs[base+restart-1] & 0x100),
                         ('expected CS low and STB rise', LANES[i], restart))
        q, h = (self.windows[n] for n in ('quiet','replacement'))
        for k in range(SPAN):
            if (rows[q+k] ^ rows[h+k]) & PINS:
                raise ValueError(('peer drift', k, hex(rows[q+k]), hex(rows[h+k])))
        samples = rows[h+LEAD:h+LEAD+TRANSFER]
        return sha(b''.join((v & PINS).to_bytes(3,'big') for v in samples))

    def check_f(self, rows):
        observed = []
        for start, want in self.jobs:
            oe = lambda j: (rows[start+j] >> 8) & 255
            need(not oe(-1) and all(oe(j) & 8 for j in range(37)) and not oe(37),
                 ('UIO3 marker', start))
            byte = sum((0 if oe(6+4*j)&32 else 1) << (7-j) for j in range(8))
            need(byte == want, ('UIO5 bits', start, byte, want))
            observed.append(f'{byte:02X}')
        return observed

    def check(self, rows):
        need(len(rows) == len(self.inputs), ('clocks',len(rows),len(self.inputs)))
        self.check_host(rows)
        trace = self.check_peers(rows)
        print('F pin bytes', self.check_f(rows))
        for t, (x,y) in enumerate(zip(rows,self.golden())):
            if x & PINS != y:
                raise ValueError(('nonserial pins', t, hex(x & PINS), hex(y)))
        print('matched peer trace', TRANSFER, 'ticks, SHA256', trace)
        # Perturb one real sample per control, then restore it before the next.
        hot = self.windows['replacement']
        controls = [
            (hot+LEAD+LAND[2], 1<<22, self.check_peers),
            (hot+LEAD+23, 1<<12, self.check_peers),
            (self.jobs[-1][0]+6, 1<<13, self.check_f),
            (self.echo[-1][0]+4*4095, 1<<16, self.check_host),
            (self.echo[-1][2], 1<<16, self.check_host),
        ]
        for tick, mask, read in controls:
            rows[tick] ^= mask
            try:
                read(rows)
            except ValueError as e:
                print('rejected in-memory mutation', str(e))
            else:
                raise ValueError(('mutation escaped',tick,mask))
            finally:
                rows[tick] ^= mask


def main(action):
    run = Run().build()
    data = run.packed()
    print('90 MHz stimulus', sha(data), len(run.inputs), 'ticks', len(run.frames), 'live frames')
    print('boot', sha(run.original), 'replacement F', sha(run.replacement))
    print('window origins', run.windows, 'transfer', LEAD, LEAD+TRANSFER)
    print('A–E post-WAIT offsets from CS assertion', LAND)
    if action == 'make':
        run.golden()
        need(not Path('out.hex').exists(), 'fresh job required')
        with Path('stim.txt').open('xb') as f:
            f.write(data)
    elif action == 'check':
        need(Path('stim.txt').read_bytes() == data, 'changed stimulus')
        raw = Path('out.hex').read_bytes()
        lines = raw.splitlines()
        need(all(len(x)==6 and all(c in b'0123456789abcdefABCDEF' for c in x) for x in lines),
             'expected six known hex digits')
        run.check([int(row,16) for row in lines])
        print('PASS out.hex SHA256', sha(raw))
    else:
        raise SystemExit('peers.py make|check')


if __name__ == '__main__':
    main(sys.argv[1])

