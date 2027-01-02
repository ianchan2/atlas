# SPDX-License-Identifier: Apache-2.0
"""Replay the complete round through three pinned libsigrokdecode decoders."""
import argparse
from array import array
from collections import Counter
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
import sys
from types import ModuleType


REV = '71f451443029322d57376214c330b518efd84f88'
PIN = {
    'common/srdhelper/mod.py': '602b27901820a27af5fcf317b34af1a17d1449fa1ad21279507d1d5ab8acebd6',
    'spi/pd.py': 'ef9cac5098404dc164094712e9175ba3715233248d8bbc23cb85ed3fc51d5d3d',
    'uart/pd.py': '67655f53162c531bc6eb77d9d29b384edec80a2dd5bd741897b4aa2afc52ffcc',
    'i2c/pd.py': 'b6899137fb5b505433e696d319b7f3cc88519b43e2a2e7fea1a9f770ba10a305',
}
HZ = 60_000_000
TICKS = 714400
EXCHANGES = 128
# Packed sample, low to high bytes: resolved UIO, UI, UO.
CHANNELS = {'spi': (12, 17, 0, 11), 'uart': (4, 20), 'i2c': (7, 6)}
OPTIONS = {'spi': dict(cpol=1, cpha=1), 'uart': dict(baudrate=1_000_000), 'i2c': {}}


def models(pd):
    files = {name: (pd / name).read_bytes() for name in PIN}
    for name, data in files.items():
        if sha256(data).hexdigest() != PIN[name]:
            raise ValueError(f'unexpected source digest for {name}')

    api = sys.modules['sigrokdecode'] = ModuleType('sigrokdecode')
    api.Decoder = object
    api.OUTPUT_PYTHON, api.OUTPUT_ANN, api.OUTPUT_BINARY, api.OUTPUT_META = range(4)
    api.SRD_CONF_SAMPLERATE = 4
    helper = sys.modules['common.srdhelper'] = ModuleType('common.srdhelper')
    path = 'common/srdhelper/mod.py'
    exec(compile(files[path], path, 'exec'), vars(helper))
    result = {}
    for name in CHANNELS:
        scope = {'__name__': name}
        path = name + '/pd.py'
        exec(compile(files[path], path, 'exec'), scope)
        result[name] = scope['Decoder']
    return result


def capture(folder):
    stim = (folder / 'stim.txt').read_bytes()
    output = folder / 'out.hex'
    raw = (output if output.exists() else folder / 'rtl/out.hex').read_bytes()
    wave = array('I')
    for line in stim.splitlines():
        n, v = line.split()
        count, value = int(n), int(v, 16)
        if not 0 < count <= TICKS - len(wave) or not 0 <= value < 1 << 18:
            raise ValueError('invalid stimulus or speed other than 60 MHz')
        wave.extend(array('I', [value & 0xffff]) * count)

    rows = raw.splitlines()
    if len(wave) != TICKS or len(rows) != TICKS:
        raise ValueError('incomplete or extra capture samples')
    for i, row in enumerate(rows):
        pins = int(row, 16)
        enable = (pins >> 8) & 255
        if not 0 <= pins < 1 << 24 or ~wave[i] & enable:
            raise ValueError(f'invalid output or dual drive at tick {i}')
        # Same wired-AND resolution as test/pins.sv.
        wave[i] = (pins & 0xff0000) | (wave[i] & (~enable | pins))
    return wave, {'stim.txt': sha256(stim).hexdigest(), 'out.hex': sha256(raw).hexdigest()}


class EndOfCapture(Exception):
    pass


def reader(d, wave, channels):
    """Visit every channel transition plus exact decoder-requested sample times."""
    mask = sum(1 << bit for bit in channels)
    edges = (i for i in range(1, len(wave)) if (wave[i-1] ^ wave[i]) & mask)
    edge = next(edges, len(wave))
    d.samplenum = -1

    def wait(conditions):
        nonlocal edge
        rules = conditions if isinstance(conditions, list) else [conditions]
        start = d.samplenum
        deadlines = [start + r['skip'] for r in rules if 'skip' in r]
        deadline = min(deadlines, default=len(wave)) if all(rules) else start + 1
        while True:
            t = min(edge, deadline)
            if t >= len(wave):
                raise EndOfCapture
            if t == edge:
                edge = next(edges, len(wave))
            before, after = wave[max(t-1, 0)], wave[t]

            def matches(key, value):
                if key == 'skip':
                    return t == start + value
                bit = 1 << channels[key]
                old, new = bool(before & bit), bool(after & bit)
                return {'r': new and not old, 'f': old and not new,
                        'e': new != old, 'h': new}[value]

            d.matched = [all(matches(k, v) for k, v in r.items()) for r in rules]
            if any(d.matched):
                d.samplenum = t
                return tuple((after >> bit) & 1 for bit in channels)
    return wait


def decode(cls, wave):
    d = cls()
    api = sys.modules['sigrokdecode']
    events = []

    def put(start, end, kind, packet):
        if kind == api.OUTPUT_ANN and 'warning' in d.annotations[packet[0]][0]:
            events.append((start, 'WARNING', packet[1][0]))
        if kind != api.OUTPUT_PYTHON or packet[0] in ('BITS', 'IDLE'):
            return
        label, *fields = packet
        if label == 'TRANSFER':
            fields = [tuple(byte.val for byte in line) for line in fields]
        if d.id == 'uart' and label == 'DATA':
            fields[1] = fields[1][0]
        events.append((start, label, *fields))

    d.options = {o['id']: o['default'] for o in d.options}
    d.options.update(OPTIONS[d.id])
    d.has_channel = lambda i: 0 <= i < len(CHANNELS[d.id])
    d.register = lambda kind, **kwargs: kind
    d.put = put
    d.wait = reader(d, wave, CHANNELS[d.id])
    d.metadata(api.SRD_CONF_SAMPLERATE, HZ)
    d.start()
    try:
        d.decode()
    except EndOfCapture:
        if d.id == 'uart' and d.state != d.idle_state:
            raise ValueError('UART ended during a frame')
        return events
    raise RuntimeError(f'{d.id} stopped before end of capture')


def origin(i):
    # Eight slots during each bank load, then eight alongside F transactions.
    bank, slot = divmod(i, 16)
    base = 197876 + bank * 64480
    return base + (200 + slot * 4200 if slot < 8 else 33401 + (slot-8) * 3788)


def expected(name):
    """Packet contracts at zero-based sample numbers in this schedule."""
    if name == 'spi':
        yield (0, 'CS-CHANGE', None, 1)
    for i in range(EXCHANGES):
        t = origin(i)
        if name == 'spi':
            req = (0x53 + i * 73) & 255
            reply = req ^ 0xa5
            yield (t, 'CS-CHANGE', 1, 0)
            yield (t+47, 'DATA', req, 255)
            yield (t+287, 'DATA', 255, reply)
            yield (t+540, 'CS-CHANGE', 0, 1)
            yield (t, 'TRANSFER', (req, 255), (255, reply))
        elif name == 'uart':
            req = (255 - i * 113) & 255
            for line, byte in enumerate((req, (req+1) & 255)):
                start = t + 50 + line * 660
                yield (start, 'STARTBIT', line, 0)
                yield (start+60, 'DATA', line, byte)
                yield (start+540, 'STOPBIT', line, 1)
                yield (start, 'FRAME', line, (byte, True))
        elif name == 'i2c':
            address = 0x48 + i % 2
            yield (t+40, 'START', None)
            yield (t+184, 'ADDRESS READ', address)
            yield (t+1384, 'ACK', None)
            yield (t+1534, 'DATA READ', (address*2+1) ^ 0xc9)
            yield (t+2734, 'NACK', None)
            yield (t+2964, 'STOP', None)


def difference(name, events):
    return next(((want, got) for want, got in zip_longest(expected(name), events)
                 if want != got), None)


# First exchange only. Flip a full cell, then test a separate framing fault.
# (description, packed channel, start offset, duration, expected observed event)
FAULTS = {
    'spi': [('miso', 17, 275, 30, ('DATA', 255, 0x76)),
            ('missing_clock', 12, 482, 15, ('CS-CHANGE', 0, 1))],
    'uart': [('tx', 20, 770, 60, ('DATA', 1, 1)),
             ('stop', 20, 1250, 60, ('INVALID STOPBIT', 1, 0))],
    'i2c': [('sda', 6, 1454, 150, ('DATA READ', 0xd8)),
            ('missing_ack', 6, 1304, 150, ('NACK', None))],
}


def controls(cls, wave):
    rejected = {}
    for label, bit, offset, duration, changed in FAULTS[cls.id]:
        bad = wave[:]
        first = origin(0) + offset
        for t in range(first, first + duration):
            bad[t] ^= 1 << bit
        failure = difference(cls.id, decode(cls, bad))
        if not failure or not failure[1] or failure[1][1:] != changed:
            raise ValueError(f'{cls.id} {label} control failed: {failure}')
        rejected[label] = failure[1]
    return rejected


def report(pd, folder):
    decoders = models(pd)
    wave, hashes = capture(folder)
    result = dict(samples=len(wave), hz=HZ, capture_sha256=hashes, libsigrokdecode=REV)
    for name, cls in decoders.items():
        events = decode(cls, wave)
        failure = difference(name, events)
        if failure:
            raise ValueError(f'{name} expected {failure[0]}, observed {failure[1]}')
        payload = json.dumps(events, separators=(',', ':')).encode()
        counts = Counter(e[1] for e in events)
        row = dict(exchanges=EXCHANGES, events=counts, events_sha256=sha256(payload).hexdigest(),
                   rejected=controls(cls, wave))
        if name in ('spi', 'i2c'):
            # Extra partial words may produce no decoder packet. Check both
            # clock edges too. I2C has one extra clock rise to prepare STOP.
            bit = 1 << CHANNELS[name][0]
            transitions = sum(bool((wave[i] ^ wave[i-1]) & bit) for i in range(1, len(wave)))
            cycles = 16 if name == 'spi' else 19
            if not wave[0] & bit or transitions != 2 * cycles * EXCHANGES:
                raise ValueError(f'{name} clock framing')
            row['clock_edges'] = transitions
        result[name] = row
    return result


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('pd', type=Path)
    ap.add_argument('capture', type=Path)
    args = ap.parse_args()
    print(json.dumps(report(args.pd, args.capture), sort_keys=True, indent=2))
