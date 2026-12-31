"""USB low-speed OUT with lost-ACK recovery. Run from the submission tree."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from fixture import Bench, asm, host, receive


def need(ok, *msg):
    if not ok:
        raise ValueError(*msg)


# Name, DATA PID phase, payload before damage, injection, wire diagnosis.
# Receipt type and next toggle are derived independently from the pin stream.
TRIALS = (
    ('first',          0, 0x5A, '',               ''),
    ('repeat-0',       0, 0x5A, '',               ''),
    ('repeat-0-bit',   0, 0x5A, 'flipped-data',   'crc16'),
    ('repeat-0-again', 0, 0x5A, '',               ''),
    ('alternate',      1, 0xFF, '',               ''),
    ('repeat-1-crc',   1, 0xFF, 'data-check',     'crc16'),
    ('repeat-1-pid',   1, 0xFF, 'pid-tail',       'pid'),
    ('repeat-1',       1, 0xFF, '',               ''),
    ('repeat-1-again', 1, 0xFF, '',               ''),
    ('old-pid-new-byte', 1, 0x42, '',             ''),
    ('other-endpoint', 0, 0xFC, 'other-endpoint', 'endpoint'),
    ('token-check',    0, 0xFC, 'token-check',    'crc5'),
    ('sync',           0, 0xFC, 'sync',           'sync'),
    ('pid',            0, 0xFC, 'pid',            'pid'),
    ('illegal-state',  0, 0xFC, 'illegal-state',  'se1'),
    ('stuff',          0, 0xFC, 'stuff',          'stuff'),
    ('data-check',     0, 0xFC, 'data-check',     'crc16'),
    ('flipped-data',   0, 0xFC, 'flipped-data',   'crc16'),
    ('short',          0, 0xFC, 'short',          'length'),
    ('eop',            0, 0xFC, 'eop',            'eop'),
    ('stuff-last',     0, 0xFC, '',               ''),
    ('repeat-0-stuff', 0, 0xFC, 'stuff',          'stuff'),
    ('repeat-0-eop',   0, 0xFC, 'eop',            'eop'),
    ('repeat-last',    0, 0xFC, '',               ''),
    ('another',        1, 0xA7, '',               ''),
    ('cross-pid',      0, 0xFF, '',               ''),
    ('repeat-cross',   0, 0xFF, '',               ''),
    ('zero',           1, 0x00, '',               ''),
    ('repeat-zero',    1, 0x00, '',               ''),
    ('fresh-zero',     0, 0x00, '',               ''),
)


# Peer serializer and polynomial-division decoder adapted from ../usb_ls.
def wire(n, width):
    return f'{n:0{width}b}'[::-1]


def checkbits(bits, width):
    """Peer serializer, reflected, low bit first."""
    rem = mask = (1 << width)-1
    for bit in bits:
        feedback = (rem & 1) ^ int(bit)
        rem >>= 1
        if feedback:
            rem ^= {5: 0x14, 16: 0xA001}[width]
    return rem ^ mask


def packet(pid, bits, corrupt=False):
    raw = '00000001' + wire(pid, 8) + bits
    coded = raw.replace('111111', '1111110')
    if corrupt:
        need('1111110' in coded, 'no stuff position')
        coded = coded.replace('1111110', '1111111', 1)
    level = 1
    out = ''
    for bit in coded:
        level ^= (bit == '0')
        out += 'KJ'[level]
    return out + '00J'


def send(name, toggle, byte):
    address = wire(1, 7) + wire(2 if name == 'other-endpoint' else 1, 4)
    crc5 = checkbits(address, 5) ^ (name == 'token-check')
    token = packet(0xE1, address + wire(crc5, 5))
    pid = (0x4B if toggle else 0xC3) ^ (name == 'pid') ^ (0x80 if name == 'pid-tail' else 0)
    crc16 = checkbits(wire(byte, 8), 16) ^ (name == 'data-check')
    data = wire(byte ^ (name == 'flipped-data'), 8) + wire(crc16, 16)
    pkt = packet(pid, data[:-8] if name == 'short' else data, name == 'stuff')
    if name == 'sync':
        pkt = pkt[:3] + 'K' + pkt[4:]
    if name == 'illegal-state':
        pkt = pkt[:17] + 'S' + pkt[18:]
    if name == 'eop':
        pkt = pkt[:-3] + '0J'
    return token, pkt


def packet_fields(levels, kind):
    """Independent line decoder, using polynomial division over received check bits."""
    def require(ok, problem):
        if not ok:
            raise ValueError(problem)

    require(len(levels) % 60 == 0, 'cadence')
    raw = levels[::60]
    require(all(levels[i*60:(i+1)*60] == bytes([v])*60 for i, v in enumerate(raw)), 'cadence')
    require(raw[-3:] == bytes((0, 0, 1)) and 0 not in raw[:-3], 'eop')
    require(3 not in raw, 'se1')
    require(raw[:8] == bytes((2, 1, 2, 1, 2, 1, 2, 2)), 'sync')
    ones, prev, stream = 0, 1, []
    for level in raw[:-3]:
        bit, prev = int(level == prev), level
        if ones == 6:
            require(bit == 0, 'stuff')
            ones = 0
        else:
            stream.append(bit)
            ones = (ones + 1) * bit
    require(ones != 6, 'stuff')
    require(len(stream) == dict(out=32, data=40, ack=16)[kind], 'length')
    def field(a, b):
        return sum(x << i for i, x in enumerate(stream[a:b]))
    pid = field(8, 16)
    require(pid >> 4 == (~pid & 15), 'pid')
    if kind == 'ack':
        require(pid == 0xD2, 'handshake')
        return
    width, divisor, good = (5, 0x25, 0x0C) if kind == 'out' else (16, 0x18005, 0x800D)
    # Seed term XOR transmitted polynomial * x^width, all incoming CRC bits included.
    value = (1 << width) - 1
    for bit in stream[16:]:
        value = (value << 1) ^ (bit << width)
    while value.bit_length() > width:
        value ^= divisor << (value.bit_length() - 1 - width)
    require(value == good, f'crc{width}')
    if kind == 'out':
        require(pid == 0xE1 and field(16, 23) == 1 and field(23, 27) == 1, 'endpoint')
    else:
        require(pid in (0xC3, 0x4B), 'data type')
        return int(pid == 0x4B), field(16, 24), len(raw)-43


@dataclass(frozen=True)
class Job:
    name: str
    token: int
    data: int
    eop: int
    phase: int
    payload: int
    stuffs: int
    decision: str
    fault: int
    expected: int


def generate():
    src = (HERE/'boot.asm').read_text()
    image, report = asm.compile_source(src)
    need(image[:6] == bytes.fromhex('6ad821111100'), 'profile or width')
    need(len(report['banks']['A']['rows']) == 256, 'lane size')
    b = Bench(90)
    b.boot(image)
    b.overlay(0, len(b), ui_mask=16)  # park separate receive pair at J

    def idle(n):
        b.tick(n, ui=0xEC)

    def frame(command, **kwargs):
        start = len(b)
        b.cmd(command, **kwargs)
        b.overlay(start, len(b)-start, ui_mask=16)

    def drive(symbols):
        start = len(b)
        for symbol in symbols:
            b.tick(60, ui=0xE4 | {'J': 8, 'K': 16, '0': 0, 'S': 24}[symbol])
        return start, len(b)

    intervals = []
    for i, (_, phase, byte, damage, why) in enumerate(TRIALS):
        # Identical reservations for every transaction. No payload or retry hint.
        for _ in range(2):
            frame(host.transaction('A', tx=0), snapshot=0x800)
        idle(60 + (i * 23) % 79)
        token, data = send(damage, phase, byte)
        a, z = drive(token)
        idle(60*(2+i % 2))
        d, end = drive(data)
        intervals.append((a, z, d, end))
        idle(60*25)
        frame(host.transaction('A', pop=True))
        frame(host.service('A', 9) if why else host.transaction('A', pop=True))
        # A third read must have no grant, also after a fault and recovery.
        frame(host.transaction('A', pop=True), snapshot=0x800)
    b.tick(12, ui=0xEC, enable=False, rst_n=False)
    return src, image, b, intervals


def requests(b, intervals):
    rx = bytes((word >> 11) & 3 for word in b.stim)
    expected, jobs = 0, []
    for (a, z, d, end), (name, phase, byte, _, why) in zip(intervals, TRIALS):
        need(d-z in (120, 180) and rx[z:d] == b'\1'*(d-z), 'peer gap', name)
        need(rx[end:end+1500] == b'\1'*1500, 'peer park', name)
        need(all((v >> 8) & 7 == 4 for v in b.stim[a:end+1500]), 'host activity', name)
        try:
            packet_fields(rx[a:z], 'out')
            toggle, payload, stuffs = packet_fields(rx[d:end], 'data')
        except ValueError as exc:
            need(str(exc) == why, 'damaged request', name, str(exc))
            decision, fault = why, 4 if why == 'crc16' else 2
            toggle = payload = stuffs = None
        else:
            need(not why and (toggle, payload) == (phase, byte), 'wrong request', name)
            fault = 0
            if toggle == expected:
                decision = 'deliver'
                expected ^= 1
            else:
                decision = 'retry'
        jobs.append(Job(name, a, d, end-60, toggle, payload, stuffs, decision, fault, expected))
    need(len(jobs) == len(TRIALS), 'missing trial')
    return jobs


def make(folder):
    src, image, b, intervals = generate()
    jobs = requests(b, intervals)
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(src)
    (folder/'image.bin').write_bytes(image)
    print(len(jobs), 'USB OUT trials,', len(b), 'ticks, SHA256', sha256(image).hexdigest())


def responses(tx, jobs):
    """Account for every cycle of DM, DP and driver enable, including silence."""
    pos, starts = 0, []
    for job in jobs:
        start = job.eop + 180
        end = start + 19*60
        need(tx[pos:start] == b'\1'*(start-pos), 'unexpected drive', job.name)
        if job.fault:
            need(tx[start:end] == b'\1'*(end-start), 'ACK on error', job.name)
            starts.append(None)
        else:
            need(all(v & 4 for v in tx[start:end]), 'missing drive', job.name)
            packet_fields(bytes(v & 3 for v in tx[start:end]), 'ack')
            starts.append(start)
        pos = end
    need(tx[pos:] == b'\1'*(len(tx)-pos), 'late output')
    return starts


def deliveries(answers, jobs):
    """Decode the actual POP grants. Check both data and non-delivery records."""
    need(len(answers) == 5*len(jobs) and all(a['accepted'] for a in answers), 'receipts')
    records = []
    for i, job in enumerate(jobs):
        _, _, first, second, empty = answers[5*i:5*i+5]
        need(not empty['rx_granted'], 'extra result', job.name)
        if job.fault:
            need(first['value'] == 0x600 | (job.fault << 1) and first['error'],
                 'wrong fault', job.name)
            records.append((None, None))
            continue
        for a in (first, second):
            need(a['rx_granted'] and not a['error'] and a['value'] == 0xC00 | (a['byte'] << 1),
                 'bad POP', job.name)
        pair = first['byte'], second['byte']
        wanted = (job.payload, job.expected) if job.decision == 'deliver' else (0, 128 | job.expected)
        need(pair == wanted, 'delivery or toggle mismatch', job.name, pair, wanted)
        records.append(pair)
    return records


def negative_checks(tx, jobs, answers):
    def reject(reason, function, *args):
        try:
            function(*args)
        except ValueError as exc:
            if exc.args[0] != reason:
                raise
        else:
            raise ValueError('accepted mutation', reason)

    retry = next(i for i, j in enumerate(jobs) if j.decision == 'retry')
    start = jobs[retry].eop + 180
    fault = next(j for j in jobs if j.name == 'repeat-0-bit')
    bad = tx.copy()
    bad[start:start+1140] = b'\1'*1140
    reject('missing drive', responses, bad, jobs)
    bad = tx.copy()
    bad[start+480:start+540] = bytes(v ^ 3 for v in bad[start+480:start+540])
    reject('pid', responses, bad, jobs)
    bad = tx.copy()
    bad[fault.eop+180:fault.eop+1320] = tx[start:start+1140]
    reject('ACK on error', responses, bad, jobs)
    # Model a second valid-looking publication with the same data and next phase.
    bad_answers = answers.copy()
    for k, value in enumerate((jobs[retry].payload, jobs[retry].expected)):
        index = 5*retry + 2 + k
        bad_answers[index] = dict(answers[index], byte=value, value=0xC00 | (value << 1))
    reject('delivery or toggle mismatch', deliveries, bad_answers, jobs)


def check(folder, trace):
    src, image, b, intervals = generate()
    need((folder/'boot.asm').read_text() == src and (folder/'image.bin').read_bytes() == image,
         'firmware change')
    need(json.loads((folder/'calls.json').read_bytes()) == dict(calls=b.calls, clocks=len(b)),
         'host change')
    with (folder/'stim.txt').open() as f:
        for word, run in groupby(b.stim):
            need(f.readline() == f'{sum(1 for _ in run)} {word:05x}\n', 'stimulus change')
        need(not f.read(), 'extra stimulus')
    jobs = requests(b, intervals)
    need(trace.stat().st_size == len(b)*7, 'trace length')
    tx = bytearray()
    with trace.open('rb') as f:
        for i, line in enumerate(f):
            need(re.fullmatch(rb'[a-fA-F0-9]{6}\n', line), 'trace syntax', i)
            word = int(line, 16)
            need(word & 0xf0ffff == 0xf00000, 'unexpected other output', i)
            tx.append((word >> 17) & 7)
    need(len(tx) == len(b), 'trace length')
    starts = responses(tx, jobs)
    answers = receive(folder, trace)
    records = deliveries(answers, jobs)
    negative_checks(tx, jobs, answers)
    print('case,out_start,data_start,eop_to_J,phase,wire_byte,stuffs,decision,fault,ack_start,pop0,pop1,delivered,next')
    delivered = []
    for j, start, (first, second) in zip(jobs, starts, records):
        def hx(x):
            return '' if x is None else f'{x:02X}'
        data = hx(first) if j.decision == 'deliver' else ''
        if data:
            delivered.append(data)
        row = (j.name, j.token, j.data, j.eop, j.phase, hx(j.payload), j.stuffs, j.decision,
               j.fault, start, hx(first), hx(second), data, j.expected)
        print(*('' if x is None else x for x in row), sep=',')
    need(delivered == '5A FF FC A7 FF 00 00'.split(), 'application stream', delivered)
    acks = sum(t is not None for t in starts)
    print('PASS USB low-speed OUT,', acks, 'ACK,', len(delivered), 'delivered,',
          acks-len(delivered), 're-ACK only,', len(jobs)-acks, 'rejected,',
          len(b), 'ticks, four mutations rejected')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
