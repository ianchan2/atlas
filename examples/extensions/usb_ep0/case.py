"""One cold boot. Identical Atlas polls, variable USB peer. See README.md."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from fixture import Bench, asm, host, receive
from wire import BIT, ACK, DATA0, DATA1, IN, OUT, SETUP, Packet, decode, encode, need

DEVICE = bytes.fromhex('12 01 00 02 00 00 00 08 FF 12 78 56 00 01 00 00 00 01')
SEEDS = (0, 1, 0xFF, 0x80, 0x55, 0xA3, 0x0F)
SLOT = 7100
# Name, USB target, peer action, damaged packet/field, expected diagnosis.
# The peer reserves IN time by packet size, never drives the device data.
TRIALS = (
    ('unsolicited',    0, 'in8',   '',             'stage'),
    ('bad-request',    0, 'get18', 'data-crc',     'CRC16'),
    ('bad-setup',      0, 'get8',  'token-crc',    'CRC5'),
    ('probe',          0, 'get8',  '',             ''),
    ('early-status',   0, 'out',   '',             'stage'),
    ('early-address',  5, 'in8',   '',             'address'),
    ('probe-lost',     0, 'in8',   'ack-absent',   'absent'),
    ('probe-retry',    0, 'in8',   '',             ''),
    ('probe-stale',    0, 'in8',   '',             'stage'),
    ('short-eop',      0, 'out',   'data-eop',     'EOP'),
    ('probe-end',      0, 'out',   '',             ''),
    ('repeat-out',     0, 'out',   '',             ''),
    ('other-value',    0, 'set6',  '',             'request'),
    ('pending',        0, 'set5',  '',             ''),
    ('before-status',  5, 'in0',   '',             'address'),
    ('status-lost',    0, 'in0',   'ack-absent',   'absent'),
    ('before-commit',  5, 'get18', '',             'address'),
    ('status-corrupt', 0, 'in0',   'ack-pid',      'PID'),
    ('commit',         0, 'in0',   '',             ''),
    ('old-setup',      0, 'get18', '',             'address'),
    ('other-length',   5, 'get9',  '',             'request'),
    ('read',           5, 'get18', '',             ''),
    ('old-in',         0, 'in8',   '',             'address'),
    ('bytes-0-7',      5, 'in8',   '',             ''),
    ('wrong-ep',       5, 'in8s',  'token-ep',     'endpoint'),
    ('bad-in',         5, 'in8s',  'token-crc',    'CRC5'),
    ('middle-lost',    5, 'in8s',  'ack-absent',   'absent'),
    ('middle-corrupt', 5, 'in8s',  'ack-se1',      'SE1'),
    ('bytes-8-15',     5, 'in8s',  '',             ''),
    ('illegal-line',   5, 'in2',   'token-se1',    'SE1'),
    ('bytes-16-17',    5, 'in2',   '',             ''),
    ('late-in',        5, 'in2',   '',             'stage'),
    ('wrong-toggle',   5, 'out0',  '',             'toggle'),
    ('bad-status',     5, 'out',   'data-crc',     'CRC16'),
    ('finish',         5, 'out',   '',             ''),
    ('finish-again',   5, 'out',   '',             ''),
    ('interrupted',    5, 'get18', '',             ''),
    ('prefix',         5, 'in8',   '',             ''),
    ('new-setup',      5, 'get18', '',             ''),
    ('restart-0',      5, 'in8',   '',             ''),
    ('restart-8',      5, 'in8s',  '',             ''),
    ('tail-lost',      5, 'in2',   'ack-absent',   'absent'),
    ('restart-16',     5, 'in2',   '',             ''),
    ('restart-end',    5, 'out',   '',             ''),
)


@dataclass(frozen=True)
class Window:
    name: str
    begin: int
    end: int
    token: tuple
    follow: tuple
    wanted: str


def generate():
    src = (HERE/'boot.asm').read_text()
    image, report = asm.compile_source(src)
    need(image[:6] == bytes.fromhex('6ad811111100'), 'profile')
    b = Bench(60)
    b.boot(image)
    for seed in SEEDS:
        b.cmd(host.transaction('B', tx=seed), snapshot=0x800)
    windows = []
    for i, (name, address, action, damage, wanted) in enumerate(TRIALS):
        start = len(b)
        b.cmd(host.transaction('A', tx=0), snapshot=0x800)
        begin = len(b)
        b.tick(SLOT-384)
        end = len(b)
        a = begin + 41 + (i*29) % 97
        gap = 80 + (i*17) % 57

        def send(at, part, pid, body=b''):
            hurt = damage.removeprefix(part+'-') if damage.startswith(part+'-') else ''
            levels = encode(pid, body, hurt)
            return (at, at+BIT*len(levels), levels)

        pid = IN if action.startswith('in') else OUT if action.startswith('out') else SETUP
        token = send(a, 'token', pid, address | (128 if damage == 'token-ep' else 0))
        if pid == IN:
            cells = dict(in0=35, in8=99, in8s=100, in2=52)[action]
            follow = send(token[1]+(2+cells)*BIT+gap, 'ack', ACK)
        elif pid == OUT:
            follow = send(token[1]+gap, 'data', DATA0 if action == 'out0' else DATA1)
        else:
            request = ([128, 6, 0, 1, 0, 0, int(action[3:]), 0] if action.startswith('get')
                       else [0, 5, int(action[3:]), 0, 0, 0, 0, 0])
            follow = send(token[1]+gap, 'data', DATA0, bytes(request))
        need(follow[1] + (0 if pid == IN else 21*BIT) < end, 'slot too small', name)
        windows.append(Window(name, begin, end, token[:2], follow[:2], wanted))
        # Receipt expectations do not affect a single DIN, STB or CS sample.
        b.cmd(host.transaction('A', pop=True))
        b.cmd(host.service('A', 9), ack=bool(wanted))
        b.cmd(host.transaction('A', pop=True), snapshot=0x800)
        need(len(b)-start == SLOT, 'poll period')
        for at, _, levels in (token, follow):
            for k, level in enumerate(levels):
                b.overlay(at+k*BIT, BIT, ui_mask=24, ui=level << 3)
    b.tick(1800)
    for _ in SEEDS:
        b.cmd(host.transaction('B', pop=True))
    b.cmd(host.transaction('B', pop=True), snapshot=0x800)
    b.tick(12, enable=False, rst_n=False)
    # Default Bench UI3/UI4 = 11. Park the separate receiver at J everywhere
    # except in the two scripted peer intervals per poll, including during TX.
    pos = 0
    for w in windows:
        for a, z in (w.token, w.follow):
            b.overlay(pos, a-pos, ui_mask=16)
            pos = z
    b.overlay(pos, len(b)-pos, ui_mask=16)
    need(len(b) < 520000 and len(report['banks']['A']['rows']) <= 256, 'budget')
    return src, image, b, windows


def make(folder):
    src, image, b, windows = generate()
    inputs(b, windows)
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(src)
    (folder/'image.bin').write_bytes(image)
    print(len(windows), 'EP0 transactions,', len(b), 'ticks, SHA256', sha256(image).hexdigest())


@dataclass(frozen=True)
class State:
    address: int = 0
    stage: str = 'idle'
    length: int = 0
    offset: int = 0

    def receipt(self):
        # Convert semantic state to the expected result record, never vice versa.
        phase = {'idle': 0, 'set': 127, 'done': 5, 'read': 3 if self.length == 8
                 else 7+self.offset//8, 'status': 4 if self.length == 8 else 10}
        return (128 if self.address else 0) | phase[self.stage]


@dataclass(frozen=True)
class Decision:
    name: str
    token: str
    follow: str
    before: State
    after: State
    why: str
    reply: Packet
    start: int
    end: int

    @property
    def fault(self):
        if not self.why:
            return 0
        return {'absent': 1, 'EOP': 2, 'SE1': 2}.get(self.why, 4)


def inspect_rx(rx, windows):
    """Infer transfer position, valid responses and progress from the receive pins."""
    state = State()
    decisions, pos = [], 0
    for w in windows:
        a, z = w.token
        d, e = w.follow
        need(pos <= w.begin <= a < z < d <= e < w.end, 'window', w.name)
        need(rx[pos:a] == b'\1'*(a-pos) and rx[z:d] == b'\1'*(d-z), 'peer overlap', w.name)
        pos = e
        before, reply, start, end = state, None, None, None

        def read(lo, hi):
            try:
                return decode(rx[lo:hi]), ''
            except ValueError as exc:
                return None, str(exc)

        token, error = read(a, z)
        follow, problem = read(d, e)
        why = ''
        try:
            need(not error, error)
            need(token.address == state.address, 'address')
            need(token.ep == 0, 'endpoint')
            if token.pid == IN:
                need(state.stage in ('read', 'set'), 'stage')
                if state.stage == 'set':
                    reply = Packet(DATA1)
                    new = State(5)
                else:
                    k = state.offset
                    data = DEVICE[k:min(state.length, k+8)]
                    reply = Packet(DATA0 if k == 8 else DATA1, data, stuff=int(k in (8, 16)))
                    k += len(data)
                    stage = 'status' if k == state.length else 'read'
                    new = State(state.address, stage, state.length, k)
                start = z+2*BIT
                end = start+(35+8*len(reply.data)+reply.stuff)*BIT
                need(2*BIT <= d-end < 4*BIT, 'ACK spacing')
                need(not problem, problem)
                need(follow.pid == ACK, 'handshake')
                state = new
            else:
                need(2*BIT <= d-z < 4*BIT, 'DATA spacing')
                need(not problem, problem)
                if token.pid == SETUP:
                    need(follow.pid == DATA0, 'toggle')
                    data = follow.data
                    if data in (bytes.fromhex('8006000100000800'), bytes.fromhex('8006000100001200')):
                        state = State(state.address, 'read', data[6])
                    else:
                        need(not state.address and data == bytes.fromhex('0005050000000000'), 'request')
                        state = State(0, 'set')
                else:
                    need(token.pid == OUT and state.stage in ('status', 'done'), 'stage')
                    need(follow.pid == DATA1, 'toggle')
                    need(not follow.data, 'status length')
                    state = State(state.address, 'done')
                reply, start, end = Packet(ACK), e+2*BIT, e+21*BIT
        except ValueError as exc:
            why = str(exc)
            need(state == before, 'changed state on failure')
        need(why == w.wanted, 'diagnosis', w.name, why, w.wanted)
        if reply:
            need(end < w.end and rx[start:end] == b'\1'*(end-start), 'peer during drive', w.name)
        decisions.append(Decision(w.name, error or token.display(), problem or follow.display(),
                                  before, state, why, reply, start, end))
    need(rx[pos:] == b'\1'*(len(rx)-pos), 'peer tail')
    return decisions


def inputs(b, windows):
    # Prove identical command waveforms across jobs after excluding only D-/D+.
    host_bits = bytes((v >> 8) & 7 for v in b.stim)
    pattern = host_bits[windows[0].begin-96:windows[0].end+288]
    need(len(pattern) == SLOT, 'first poll')
    for w in windows:
        need(host_bits[w.begin-96:w.end+288] == pattern, 'variable command', w.name)
        need(host_bits[w.begin:w.end] == b'\4'*(w.end-w.begin), 'serial activity', w.name)
    return inspect_rx(bytes((v >> 11) & 3 for v in b.stim), windows)


def responses(tx, jobs):
    """Check OE and both levels over the entire run, even outside the poll windows."""
    pos, delivered, completed = 0, b'', []
    for j in jobs:
        if not j.reply:
            continue
        need(tx[pos:j.start] == b'\1'*(j.start-pos), 'extra drive', j.name)
        driven = tx[j.start:j.end]
        need(len(driven) == j.end-j.start and all(x & 4 for x in driven), 'drive gap', j.name)
        packet = decode(bytes(x & 3 for x in driven))
        need(packet == j.reply, 'wrong packet', j.name, packet.display(), j.reply.display())
        pos = j.end
        if j.why:
            continue
        if j.after.stage == 'read' and j.after.offset == 0:
            delivered = b''
        elif j.before.stage == 'read' and packet.pid in (DATA0, DATA1):
            delivered += packet.data
        elif j.before.stage == 'status' and j.after.stage == 'done':
            need(delivered == DEVICE[:j.before.length], 'read assembly', j.name)
            completed.append(delivered)
    need(tx[pos:] == b'\1'*(len(tx)-pos), 'extra tail')
    need(completed == [DEVICE[:8], DEVICE, DEVICE], 'completed reads')
    return completed


def busy(b):
    # Independent B prediction, including setup, refill, terminal and relaunch.
    pulse = bytearray(b'\1'*len(b))
    first = b.calls[1]['close']+6
    for seed in SEEDS:
        for group in range(230):
            for i in range(16):
                k = first+195*group+12*i
                pulse[k:k+5] = b'\0'*5
        first += 44857
    return pulse


def load_check(actual, expected):
    need(actual == expected, 'B waveform')


def receipts(answers, jobs):
    n = len(SEEDS)
    need(len(answers) == 2*n+4*len(jobs)+1, 'answer count')
    for i, j in enumerate(jobs):
        p = n+4*i
        push, result, recover, empty = answers[p:p+4]
        need(push['tx_granted'] and push['value'] == 0x800, 'PUSH', j.name)
        need(empty['accepted'] and empty['value'] == 0x800, 'extra result', j.name)
        need(recover['accepted'] == bool(j.fault), 'service 9', j.name)
        value = 0x600 | (j.fault << 1) if j.fault else 0xC00 | (j.after.receipt() << 1)
        need(result['rx_granted'] and result['value'] == value, 'result', j.name, value, result)
    for seed, ans in zip(SEEDS, answers[-n-1:-1]):
        # Independent CRC-8 polynomial division. Each group folds 16 identical bits.
        r = seed
        for count in range(230, 0, -1):
            r = (r << 16) ^ ((0xFFFF if count & 1 else 0) << 8)
            while r.bit_length() > 8:
                r ^= 0x107 << (r.bit_length()-9)
        need(ans['rx_granted'] and ans['value'] == 0xC00 | (r << 1), 'B CRC', seed)
    need(all(a['tx_granted'] for a in answers[:n]) and answers[-1]['value'] == 0x800, 'B queue')


def reject(reason, f, *args):
    try:
        f(*args)
    except ValueError as exc:
        need(exc.args[0] == reason, 'wrong rejection', reason, exc)
    else:
        raise ValueError('accepted mutation', reason)


def mutations(tx, jobs, answers, pulses):
    by_name = {j.name: j for j in jobs}
    first, retry = by_name['bytes-0-7'], by_name['bytes-8-15']
    bad = tx.copy()
    bad[retry.start:retry.end] = b'\1'*(retry.end-retry.start)
    reject('drive gap', responses, bad, jobs)
    bad = tx.copy()
    i = first.start+25*BIT
    bad[i:i+BIT] = bytes(x ^ 3 for x in tx[i:i+BIT])
    reject('CRC16', responses, bad, jobs)
    bad = tx.copy()
    wrong = encode(DATA0, DEVICE[:8])
    need(len(wrong)*BIT == first.end-first.start, 'mutation size')
    bad[first.start:first.end] = b''.join(bytes([4+x])*BIT for x in wrong)
    reject('wrong packet', responses, bad, jobs)
    bad = tx.copy()
    bad[first.start+5] ^= 3
    reject('cadence', responses, bad, jobs)
    bad = tx.copy()
    bad[first.end-1] &= 3
    reject('drive gap', responses, bad, jobs)
    for invalid, valid in [('old-in', 'bytes-0-7'), ('bad-status', 'finish')]:
        i = next(k for k, j in enumerate(jobs) if j.name == invalid)
        good = by_name[valid]
        where = good.start-(jobs.index(good)-i)*SLOT
        bad = tx.copy()
        bad[where:where+good.end-good.start] = tx[good.start:good.end]
        reject('extra drive', responses, bad, jobs)
    bad = answers.copy()
    k = len(SEEDS)+4*jobs.index(by_name['status-lost'])+1
    bad[k] = dict(answers[k], value=0xD00, error=False, byte=128)
    reject('result', receipts, bad, jobs)
    altered = pulses.copy()
    altered[first.start] ^= 1
    reject('B waveform', load_check, altered, pulses)


def check(folder, trace):
    src, image, b, windows = generate()
    need((folder/'boot.asm').read_bytes() == src.encode() and
         (folder/'image.bin').read_bytes() == image, 'firmware changed')
    need(json.loads((folder/'calls.json').read_bytes()) == dict(calls=b.calls, clocks=len(b)),
         'host changed')
    with (folder/'stim.txt').open() as f:
        for v, run in groupby(b.stim):
            need(f.readline() == f'{sum(1 for _ in run)} {v:05x}\n', 'stim changed')
        need(not f.read(), 'trailing stimulus')
    jobs = inputs(b, windows)
    need(trace.stat().st_size == 7*len(b), 'trace size')
    tx, load = bytearray(), bytearray()
    with trace.open('rb') as f:
        for tick, line in enumerate(f):
            need(re.fullmatch(rb'[a-fA-F0-9]{6}\n', line), 'syntax', tick)
            word = int(line, 16)
            need(word & 0xE0FFFF == 0xE00000, 'unowned output', tick)
            tx.append((word >> 17) & 7)
            load.append((word >> 20) & 1)
    load_check(load, busy(b))
    completed = responses(tx, jobs)
    answers = receive(folder, trace)
    receipts(answers, jobs)
    mutations(tx, jobs, answers, load)
    print('trial,SOP,token,follow,reply_at,reply,stuff,stop,fault,POP,state_before,state_after')
    for i, (w, j) in enumerate(zip(windows, jobs)):
        result = answers[len(SEEDS)+4*i+1]
        print(j.name, w.token[0], j.token, j.follow, j.start or '',
              j.reply.display() if j.reply else '-', j.reply.stuff if j.reply else '',
              j.why or 'ok', j.fault, f"{result['byte']:02X}", f'{j.before.receipt():02X}',
              f'{j.after.receipt():02X}', sep=',')
    print('Completed reads', *(data.hex().upper() for data in completed))
    print('PASS USB EP0,', len(jobs), 'polls,', sum(j.reply is None for j in jobs), 'silent,',
          sum(j.reply is not None and bool(j.why) for j in jobs), 'failed ACKs after IN,',
          len(SEEDS)*230*16, 'B pulses,', len(b), 'ticks, nine mutations rejected')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
