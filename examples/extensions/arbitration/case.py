"""Classical CAN on one simulated, wired-dominant Atlas pad."""
from itertools import groupby
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT if (ROOT/'fixture.py').is_file() else ROOT/'candidate'))
from fixture import Bench, host, join, receive

BIT = 120
LOCAL = 0x403
# label, queued byte, winner ID, winner data, first differing wire bit, status
CASES = (
    ('control',   0xA5, LOCAL, 0xA5, None, 0),
    ('lost10',    0xA5, 0x123, 0x00,    1, 2),
    ('lost1',     0xA5, 0x401, 0xFF,   11, 2),
    ('lost0',     0xA5, 0x402, 0x36,   12, 2),
    ('crc',       0xA5, 0x402, 0x36,   12, 3),
    ('stuff',     0xA5, 0x402, 0x36,   12, 3),
    ('delimiter', 0xA5, 0x402, 0x36,   12, 3),
    ('no-ack',    0xA5, LOCAL, 0xA5, None, 1),
    ('fresh',     0x10, LOCAL, 0x10, None, 0),
)


def encode(ident, data, fault=''):
    """Synthetic peer generator. CRC covers SOF through data before stuffing."""
    raw = f'0{ident:011b}0000001{data:08b}'
    crc = 0
    for b in raw:
        tap = (crc >> 14) ^ int(b)
        crc = ((crc << 1) & 0x7FFF) ^ (0x4599 if tap else 0)
    if fault == 'crc':
        crc ^= 1
    wire = ''
    for b in raw + f'{crc:015b}':
        wire += b
        if wire.endswith(b*5):
            wire += str(1-int(b))
    if fault == 'stuff':
        assert wire[12:18] == '000001'
        wire = wire[:17] + '0' + wire[18:]
    return wire


def peer(case):
    name, _, ident, data, cut, status = case
    field = encode(ident, data, name)
    # Pin harness prohibits simultaneous drives. A supplies the common prefix.
    outside = '1'*len(field) if cut is None else '1'*cut + field[cut:]
    ack = len(field)+1
    outside += ('0' if name == 'delimiter' else '1') + ('0' if status == 0 else '1')
    outside += '1'*(17 if status == 1 else 11)
    return outside, ack


def build():
    source, (image, report) = join({'A': (HERE/'A.asm').read_text()})
    assert report['banks']['A']['used'] == 242 and image[:6].hex() == '6ad811111100'
    bench = Bench(60)
    bench.boot(image)
    starts = []
    for case in CASES:
        _, tx, _, _, _, status = case
        bench.cmd(host.transaction('A', tx=tx))
        bench.tick(32)
        # UI3 low reaches WAIT two clocks later. TEST, CALL, then SOF.
        launch = bench.tick(6, ui=0xF4)
        starts.append(launch+6)
        for level in peer(case)[0]:
            bench.tick(BIT, outside=0xFE | int(level))
        bench.tick(32)
        bench.cmd(host.transaction('A', pop=True), byte=status)
    bench.tick(12, enable=False, rst_n=False)
    return source, image, bench, starts


def make(folder):
    source, image, bench, _ = build()
    folder.mkdir()
    bench.save(folder)
    (folder/'boot.asm').write_text(source)
    (folder/'image.bin').write_bytes(image)
    print('Classical CAN,', len(CASES), 'jobs,', len(bench), 'ticks')


def decode(line, error_flag=False):
    """Parse bus levels without the encoder. Check CRC by polynomial division."""
    bits = ''
    stuff = []
    i = count = 0
    last = None
    while len(bits) < 42:
        b = line[i]
        bits += b
        i += 1
        count = count + 1 if last == b else 1
        last = b
        if count == 5:
            assert line[i] != last, 'stuff'
            stuff.append(i)
            last, count = line[i], 1
            i += 1
    assert bits[0] == '0' and bits[12:19] == '0000001', 'control'
    remainder = int(bits, 2)
    while remainder.bit_length() > 15:
        remainder ^= 0xC599 << (remainder.bit_length()-16)
    assert remainder == 0, 'crc'
    assert line[i] == '1', 'delimiter'
    assert line[i+1] == str(int(error_flag)), 'ack'
    assert line[i+2:] == ('0'*6 if error_flag else '') + '1'*11, 'tail'
    return int(bits[1:12], 2), int(bits[19:27], 2), int(bits[27:], 2), stuff, i+1


def verify(case, levels, drive):
    """Check ownership on every pin tick, including intra-bit glitches."""
    name, _, ident, data, cut, status = case
    assert len(drive) == len(levels)*BIT, 'size'
    output = drive[::BIT]
    assert all(drive[i*BIT:(i+1)*BIT] == bytes([oe])*BIT for i, oe in enumerate(output)), 'timing'
    assert all(not oe or level == '1' for oe, level in zip(output, levels)), 'overlap'
    line = ''.join('0' if oe else level for oe, level in zip(output, levels))
    if cut is not None:
        assert levels[cut] == '0' and line[:cut] == '0100000100011'[:cut], 'prefix'
        # Only one dominant ACK may be driven by the loser.
        assert [i for i in range(cut, len(output)) if output[i]] == (
            [len(line)-12] if status == 2 else []), 'withdraw'
    if status == 3:
        try:
            decode(line)
        except AssertionError as exc:
            assert str(exc) == name, (name, str(exc))
            return line, None
        raise AssertionError('accepted invalid frame')
    result = decode(line, status == 1)
    assert result[:2] == (ident, data), 'identity'
    if name in ('lost0', 'fresh'):
        assert result[3][-1] == result[4]-2, 'final stuff'
    return line, result


def reject(fn, reason, *args):
    try:
        fn(*args)
    except AssertionError as exc:
        assert str(exc) == reason, (reason, str(exc))
        return
    raise AssertionError(('mutation survived', reason))


def challenges(case, levels, drive, wire, result):
    if case[0] == 'control':
        def flip(i):
            return wire[:i] + str(1-int(wire[i])) + wire[i+1:]
        for i, reason in [(7, 'stuff'), (41, 'crc'), (44, 'delimiter'), (45, 'ack'), (49, 'tail')]:
            reject(decode, reason, flip(i))
        late = bytearray(drive)
        late[BIT] = 1
        reject(verify, 'timing', case, levels, late)
        return 6
    if case[0] == 'lost0':
        for idx, reason in [(12, 'overlap'), (17, 'withdraw'), (result[4], 'withdraw')]:
            altered = bytearray(drive)
            altered[idx*BIT:(idx+1)*BIT] = bytes([1-altered[idx*BIT]])*BIT
            reject(verify, reason, case, levels, altered)
        return 3
    return 0


def inspect(bench, starts, oe):
    cursor = rejected = 0
    print('case,SOF,loss_tick,ACK_tick,POP,CRC,stuff_positions,wire')
    for case, begin in zip(CASES, starts):
        name, _, _, _, cut, status = case
        end = begin + len(peer(case)[0])*BIT
        assert not any(oe[cursor:begin]), 'non-idle'
        levels = ''.join(str(w&1) for w in bench.stim[begin:end:BIT])
        drive = oe[begin:end]
        wire, valid = verify(case, levels, drive)
        rejected += challenges(case, levels, drive, wire, valid)
        loss = '-' if cut is None else begin+cut*BIT
        ack, crc, stuffed = '-', '-', '-'
        if valid:
            ack = begin + valid[4]*BIT
            crc = f'{valid[2]:04X}'
            stuffed = '/'.join(map(str, valid[3]))
        print(name, begin, loss, ack, status, crc, stuffed, wire, sep=',')
        cursor = end
    assert not any(oe[cursor:]) and rejected == 9
    print('PASS Classical CAN, 9 jobs, 9 trace challenges rejected,', len(bench), 'ticks')


def check(folder, trace):
    source, image, bench, starts = build()
    assert (folder/'boot.asm').read_text() == source and (folder/'image.bin').read_bytes() == image
    assert json.loads((folder/'calls.json').read_bytes()) == dict(clocks=len(bench), calls=bench.calls)
    with (folder/'stim.txt').open() as stream:
        for word, run in groupby(bench.stim):
            assert stream.readline() == f'{sum(1 for _ in run)} {word:05x}\n'
        assert not stream.read()
    assert trace.stat().st_size == 7*len(bench)
    oe = bytearray()
    with trace.open('rb') as samples:
        for tick, raw in enumerate(samples):
            assert re.fullmatch(rb'[a-fA-F0-9]{6}\n', raw), tick
            pins = int(raw, 16)
            assert pins & 0xFEFEFF == 0xF20000, ('unexpected output', tick)
            oe.append((pins >> 8) & 1)
    assert len(receive(folder, trace)) == 2*len(CASES)
    inspect(bench, starts, oe)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
