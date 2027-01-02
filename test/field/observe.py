"""Score host replies and all 23 peripheral output bits without the assembler."""
from array import array
from binascii import crc_hqx
import json
from fixture import receive
from examples.extensions.run import headers

# Bit positions in {uo_out,uio_oe,uio_out}. Open-drain outputs idle at OE=0.
DISPLAY = dict(A=8, B=20, C=15, D=23, E=21, F=13)
QUERY = dict(A=(17, b'>RNG\n'), C=(22, b'd'))
BAUD = dict(A=115200, B=9600, C=115200, D=460800, E=9600, F=115200)
IDLE = 0xf20000


def decode(job):
    """Check the actual wire fields. Return full digits or wire bytes plus validity."""
    b = job.message
    lane = job.lane
    if lane == 'A':
        data = b[2:3]+b[4:7]
        valid = b[:2] == b'< ' and b[3] == 46 and b[-1:] == b'\n' and data.isdigit()
    elif lane == 'B':
        data = b[1:4]
        valid = b[0] == 82 and b[-1] == 13 and data.isdigit()
    elif lane == 'C':
        data = b
        valid = 128 <= b[0] < 224 and b[1] < 128
    elif lane == 'D':
        data = b[4:6]
        # Cross-check using the standard library's forward CCITT update.
        reflected = bytes(int(f'{x:08b}'[::-1], 2) for x in b)
        correct = crc_hqx(reflected, 0xffff) == 0x1d0f
        assert correct == (job.fault != 'crc')
        valid = b[:2] == b'RA' and not b[13] & 2 and correct
    elif lane == 'E':
        data = b[4:6]
        correct = sum(b[:-1]) % 256 == b[-1]
        assert correct == (job.fault != 'sum')
        valid = b[:4] == b'ZZE\x02' and correct
    else:
        data = b[2:4]
        correct = sum(b[1:5]) % 256 == b[5]
        assert correct == (job.fault != 'sum')
        valid = b[:2] == b'\xfe\x01' and correct
    assert valid == (not job.fault), job
    if valid:
        if lane in 'AB':
            distance = int(data)
        elif lane == 'C':
            distance = (data[0]-128)*128 + data[1]
        else:
            distance = int.from_bytes(data, 'little' if lane == 'F' else 'big')
        assert distance == job.value, job
    else:
        # A failed field stops staging, preserving only the earlier prefix.
        prefix = {'digit': 2, 'tag': 1, 'crc': 2, 'sum': 2, 'tracking': 2,
                  'end': len(data)}.get(job.fault, 0)
        data = data[:prefix].ljust(len(data), b'\0')
    return data + bytes([valid])


def monitor(job):
    return min(255, job.value//10 if job.lane == 'A' else job.value)


def expected(jobs, clocks):
    pins = array('I', [IDLE])*clocks
    pulses = {}

    def frame(at, port, byte):
        # Independent 8N1 serializer. Toggle away from idle for start and zeros.
        word = 512 | byte << 1
        for i in range(10):
            if not word & (1 << i):
                for k in range(at+i*64, at+(i+1)*64):
                    pins[k] ^= 1 << port

    for job in jobs:
        lane = job.lane
        if lane in QUERY:
            port, command = QUERY[lane]
            for j, byte in enumerate(command):
                frame(job.launch+3+j*645, port, byte)
            assert job.launch + len(command)*645 <= job.start
        if not job.fault:
            stop = job.start + (len(job.message)*10-1)*(7372800//BAUD[lane])
            # Regression offsets measured on the first RTL run, in clocks
            # from the leading edge of the last stop cell.
            delay = dict(A=25, B=201, D=19, E=396, F=44).get(lane)
            if lane == 'C':
                delay = 51 if job.value < 128 else 53 if job.value < 256 else 52
            pulses[job.index, lane] = stop+delay
            frame(stop+delay, DISPLAY[lane], monitor(job))
    return pins, pulses


def check_inputs(folder, jobs, ticks):
    # Reconstruct every externally driven data pin from the documented
    # packet layout and baud rate, then check the actual RLE stimulus.
    levels = array('I', [0xf8ff])*ticks
    for job in jobs:
        bit = dict(A=11, B=13, C=15, D=14, E=1, F=3)[job.lane]
        width = 7372800 // BAUD[job.lane]
        start = job.start
        for b in job.message:
            symbol = (b << 1) | 0x200
            for j in range(10):
                if not (symbol >> j & 1):
                    for t in range(start, start+width):
                        levels[t] ^= 1 << bit
                start += width
    i = 0
    for line in (folder/'stim.txt').read_text().splitlines():
        count, word = line.split()
        n = int(count)
        assert levels[i:i+n] == array('I', [int(word, 16) & 0xf8ff])*n, i
        i += n
    assert i == ticks


def verify(ticks, trace, jobs, folder):
    assert trace.stat().st_size == ticks*7
    headers(folder, trace)
    replies = receive(folder, trace)
    raw = array('I', (int(s, 16) for s in trace.read_bytes().splitlines()))
    pins, pulses = expected(jobs, ticks)
    assert len(raw) == ticks
    for k, (actual, target) in enumerate(zip(raw, pins)):
        if actual & 0xfeffff != target:
            raise ValueError(f'peripheral outputs at {k}: {actual:06x}, expected {target:06x}')
    calls = json.loads((folder/'calls.json').read_bytes())['calls'][1:]
    assert len(calls) == len(replies)
    for call, reply in zip(calls, replies):
        if call['frame']['rw'] == 2:
            assert call['frame']['payload'] == 0 and reply['tx_granted'] and reply['value'] == 2048
    table = []
    for job in jobs:
        wanted = decode(job)
        group = replies[job.pop:job.pop+len(wanted)+1]
        if [v['value'] for v in group] != [3072+2*b for b in wanted]+[2048]:
            raise ValueError(f'wrong queue status or measurement at {job.pop}')
        assert all(v['rx_granted'] and not v['error'] for v in group[:-1]), job
        assert not group[-1]['rx_granted'] and not group[-1]['error'], job
        returned = bytes(v['byte'] for v in group[:-1])
        at = pulses.get((job.index, job.lane))
        table.append(dict(round=job.index+1, lane=job.lane, start=job.start,
                          input=job.message.hex(), fault=job.fault or None,
                          record=returned.hex(), display_tick=at,
                          display=monitor(job) if at is not None else None))
    assert len(jobs) == 54 and len(replies) == 432 and len(pulses) == 39
    for j in range(6):
        x, y, z = [table[j+t*6] for t in range(3)]
        assert x['display'] != y['display'] and z['display'] is None
        assert x['start']-jobs[j].launch == y['start']-jobs[6+j].launch
        a, b = (int(r['input'], 16) for r in (y, z))
        assert bin(a^b).count('1') == 1
        assert y['start']-jobs[6+j].launch == z['start']-jobs[12+j].launch
    return table


def challenge(folder, trace, jobs, ticks):
    # Flip one accepted data cell, forge a low on an invalid sample and
    # change the query on each sender. Preserve host replies in all three.
    _, pulses = expected(jobs, ticks)
    changes = []
    for lane, bit in DISPLAY.items():
        rejected = next(j for j in jobs if j.index == 2 and j.lane == lane)
        idle = rejected.start + len(rejected.message)*10*(7372800//BAUD[lane])
        changes.extend([(pulses[0, lane]+64, bit, 64), (idle, bit, 1)])
    for lane, (port, _) in QUERY.items():
        job = next(j for j in jobs if j.lane == lane)
        changes.append((job.launch + 67, port, 64))
    data = bytearray(trace.read_bytes())
    mutated = folder / 'changed.hex'
    for at, bit, width in changes:
        old = data[at*7:(at+width)*7]
        for t in range(at, at+width):
            i = 7*t
            v = int(data[i:i+6], 16) ^ 1 << bit
            data[i:i+6] = f'{v:06x}'.encode()
        mutated.write_bytes(data)
        try:
            verify(ticks, mutated, jobs, folder)
        except ValueError as e:
            if not str(e).startswith(f'peripheral outputs at {at}:'):
                raise
        else:
            raise AssertionError('undetected corruption')
        data[at*7:(at+width)*7] = old
    # Preserve parity and ACK. Change one measurement, accept a bad
    # checksum and forge one more available byte on the final empty POP.
    calls = json.loads((folder/'calls.json').read_bytes())['calls'][1:]
    bad_crc = next(j for j in jobs if j.fault == 'crc')
    probes = [(jobs[0], 0, 1), (bad_crc, 2, 1), (jobs[-1], 3, 10)]
    for job, index, bit in probes:
        first = calls[job.pop+index]['first']
        copy = data.copy()
        for pos in (13, bit):
            i = 7*(first+4*(17-pos))
            copy[i:i+6] = f'{int(data[i:i+6],16)^0x10000:06x}'.encode()
        mutated.write_bytes(copy)
        try:
            verify(ticks, mutated, jobs, folder)
        except ValueError as e:
            if str(e) != f'wrong queue status or measurement at {job.pop}':
                raise
        else:
            raise AssertionError('undetected host corruption')
    mutated.unlink()
    return len(changes)+len(probes)
