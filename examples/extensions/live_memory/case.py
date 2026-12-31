"""Read a volatile two-byte page during live replacement of lane B."""
from array import array
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
EEPROM = HERE.parent / 'eeprom'
sys.path[:0] = [str(HERE.parents[2]), str(EEPROM)]
from fixture import Bench, host, join, receive
from examples.extensions.eeprom.case import controller
from monitor import decode

PEERS = {'A': 0, 'C': 6, 'D': 2, 'E': 1}
SLOT = 32928
REQUEST = 0x53


def firmware():
    # Sixteen 2,080-clock periods. A taken LOOP supplies the last two
    # clocks of the high half. The final high continues into idle.
    lanes = {lane: f""".lane {lane}
pulse:
PIN UIO{pin} LOW 256
DELAY 784
PIN UIO{pin} HIGH 256
DELAY 782
LOOP 16 pulse
HALT
""" for lane, pin in PEERS.items()}
    lanes['F'] = (EEPROM / 'F.asm').read_text()
    lanes['B'] = (HERE / 'B.asm').read_text()
    source, (image, _) = join(lanes)
    lanes['B'] = lanes['B'].replace('XORI 0x00', 'XORI 0xff')
    _, (update, _) = join(lanes)
    bank = host.extract_bank('B', image, update)
    assert [i for i, (x, y) in enumerate(zip(image, update)) if x != y] == [521]
    return {'boot.asm': source.encode(), 'image.bin': image, 'B.bin': bank}


def schedule():
    files = firmware()
    b = Bench(60)
    b.boot(files['image.bin'])
    bus, pulses, uart = {}, [], []

    def status(lane, value):
        b.cmd(host.diagnostic(lane))
        b.cmd(host.transaction(lane), snapshot=value)

    def arm():
        for job in range(5):
            b.cmd(host.transaction('F', job))

    def drain(*values):
        for byte in values:
            b.cmd(host.transaction('F', pop=True), byte=byte)

    def serial(value):
        close = b.cmd(host.transaction('B', REQUEST))
        uart.append((close + 7, value))

    def exchange(name, action, data):
        start = b.tick(96)
        controller(b, 400, action, 1, data, 0)
        bus[name] = (start, len(b), 400)

    arm()
    serial(REQUEST)
    exchange('commit', 'write', bytes.fromhex('36 ad'))
    drain(1, 0x36, 0xad, 0xfe, 1)
    b.cmd(host.transaction('B', pop=True), byte=REQUEST)

    arm()
    exchange('late', 'late', bytes.fromhex('9c 47 01'))
    drain(1, 0x9c, 0x47, 1)
    b.cmd(host.transaction('F', pop=True), byte=1, error=True)
    status('F', 0x405)
    b.cmd(host.service('F', 10))
    b.cmd(host.service('F', 9))
    status('F', 0x005)

    b.cmd(host.debug('B', 'pause'))
    status('B', 0x001)
    for name in ('quiet', 'swap'):
        for lane, pin in PEERS.items():
            close = b.cmd(host.transaction(lane, 0))
            pulses.append((close + 3, pin))
        arm()
        base = len(b)
        if name == 'swap':
            b.replace('B', files['B.bin'])
        else:
            b.tick(SLOT)
        assert len(b) == base + SLOT
        # Superpose just the external SCL and SDA drivers. Both host
        # waveforms and all peer inputs remain as scheduled above.
        remote = Bench(60)
        remote.tick(480)
        controller(remote, 100, 'read', 0, 2, 0)
        assert len(remote) <= SLOT
        for i, sample in enumerate(remote.stim):
            b.stim[base + i] &= sample | ~0x28
        bus[name] = (base, len(b), 100)
        if name == 'swap':
            status('B', 0x031)
        drain(0, 0xff, 0, 0, 0)
        for lane in PEERS:
            b.cmd(host.transaction(lane, pop=True), byte=0)

    b.cmd(host.debug('B', 'resume'))
    arm()
    serial(REQUEST ^ 255)
    exchange('after', 'read', 2)
    drain(1, 0xff, 0, 0, 0)
    b.cmd(host.transaction('B', pop=True), byte=REQUEST ^ 255)
    b.tick(12, enable=False, rst_n=False)
    return b, files, bus, pulses, uart


def main():
    if not __debug__ or len(sys.argv) < 2 or len(sys.argv) != {'make': 3, 'check': 4}.get(sys.argv[1]):
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE (assertions required)')
    b, files, bus, pulses, uart = schedule()
    d = Path(sys.argv[2])
    if sys.argv[1] == 'make':
        d.mkdir()
        for name, data in files.items():
            (d / name).write_bytes(data)
        b.save(d)
        print(len(b), 'ticks')
        return

    for name, data in files.items():
        assert (d / name).read_bytes() == data
    assert json.loads((d / 'calls.json').read_bytes()) == dict(clocks=len(b), calls=b.calls)
    expected = ''.join(f'{sum(1 for _ in g)} {v:05x}\n' for v, g in groupby(b.stim))
    assert (d / 'stim.txt').read_text() == expected
    trace = Path(sys.argv[3])
    answers = receive(d, trace)
    pins = array('I', (int(v, 16) for v in trace.read_bytes().splitlines()))
    review(b, bus, pulses, uart, pins, answers)


def compare(stim, pins, quiet, swap):
    """Only the three host inputs and the serial reply can differ."""
    q, s = quiet[0], swap[0]
    common = bytearray()
    for i in range(SLOT):
        assert stim[q+i] >> 8 == 0x3fc
        assert not (stim[q+i] ^ stim[s+i]) & ~0x700
        word = pins[q+i] & 0xfeffff
        if word != pins[s+i] & 0xfeffff:
            raise ValueError('isolation', i)
        common.extend(word.to_bytes(3, 'big'))
    assert sum(bool(x & 0x100) for x in stim[s:s+SLOT]) == 2 * 8226
    return sha256(common).hexdigest()


def delayed_ack(b, bus, pins, stim, observed):
    """One tick of ACK skew preserves all octets and valid timing."""
    lo, hi, rate = bus['swap']
    fall, rise, _ = observed['cells'][0][8]
    t = next(i for i in range(lo + fall, lo + rise) if pins[i] & 0x2000)
    bad = pins[:]
    bad[t] &= ~0x2000
    assert decode(stim, bad[lo:hi], rate)['messages'] == observed['messages']
    try:
        compare(b.stim, bad, bus['quiet'], bus['swap'])
    except ValueError as err:
        assert err.args == ('isolation', t - lo)
    else:
        raise AssertionError('missed one-clock ACK delay')


def check_peers(pins, pulses, uart):
    # Check every OE, output and disabled data latch except F SDA and DOUT.
    want = array('I', [0xf20000]) * len(pins)
    for first, pin in pulses:
        for j in range(16):
            low = first + j * 2080
            for t in range(low, low + 1040):
                want[t] |= 1 << (pin + 8)
    for first, expected in uart:
        bits = []
        for j in range(10):
            start = first + j * 60
            bit = int(not pins[start+30] & 0x1000)
            bits.append(bit)
            if not bit:
                for t in range(start, start+60):
                    want[t] |= 0x1000
        value = sum(v << i for i, v in enumerate(bits[1:9]))
        assert bits[0] == 0 and bits[-1] == 1 and value == expected
        print(f'B at {first} UIO4 8N1 {value:02x} for {REQUEST:02x}')
    for t, (p, target) in enumerate(zip(pins, want)):
        assert p & ~0x012000 == target, ('peer pins', t, hex(p), hex(target))


def review(b, bus, pulses, uart, pins, answers):
    check_peers(pins, pulses, uart)
    faults = [a for a in answers if a['error']]
    assert len(faults) == 1 and faults[0]['byte'] == 1
    print('F timeout at POP', faults[0]['tick'], 'diagnostic 405 -> 005')
    swap, = (c for c in b.calls if c['op'] == 'swap')
    echo = swap['first'] + 4 * 4114
    end_echo = echo + 4 * 4096
    print('B echo 512 bytes from', echo, 'ACK', swap['close'], 'diagnostic 001 -> 031')

    # Independent wire expectations in address order. The late third byte
    # would replace 36 with 01 and the preceding byte would replace AD.
    expected = {
        'commit': [(bytes.fromhex('a4 01 36 ad'), '0000')],
        'late': [(bytes.fromhex('a4 01 9c 47 01'), '00000')],
        'after': [(bytes.fromhex('a4 01'), '00'), (bytes.fromhex('a5 36 ad'), '001')],
    }
    read = [(bytes.fromhex('a4 00'), '00'), (bytes.fromhex('a5 ad 36'), '001')]
    last = 0
    for name, (lo, hi, rate) in bus.items():
        assert not any(p & 0x2000 for p in pins[last:lo])
        last = hi
        stim = b.stim[lo:hi]
        if name == 'swap':
            # The sibling decoder assumes an idle host. Project out UI0..2
            # only, after checking the actual serial exchange separately.
            stim = [(v & ~0x700) | 0x400 for v in stim]
        observed = decode(stim, pins[lo:hi], rate)
        assert observed['messages'] == expected.get(name, read), (name, observed['messages'])
        assert observed['stop'] == (1500 if name == 'late' else 300 if rate == 100 else 60)
        wire = ' Sr '.join(f'{data.hex()}/{ack}' for data, ack in observed['messages'])
        print(name, rate, 'kHz', wire, 'STOP setup', observed['stop'])
        if name == 'swap':
            delayed_ack(b, bus, pins, stim, observed)
            # The decoder checked ownership and START/Sr/STOP. Locate those
            # controller transitions directly and bound every read data cell.
            start, restart, stop = [lo + t for t in range(1, len(stim))
                                    if stim[t] & 8 and (stim[t] ^ stim[t-1]) & 32]
            data = observed['cells'][1][9:]
            first, final = lo + data[0][0], lo + data[-1][2]
            assert swap['first'] < start < restart < echo <= first < final < stop < end_echo
            print('START', start, 'Sr', restart, 'data and ninth bits', first, 'to', final,
                  'STOP', stop, 'inside swap')
    assert not any(p & 0x2000 for p in pins[last:])
    digest = compare(b.stim, pins, bus['quiet'], bus['swap'])
    print('Equal UO & FE, UIO_OE, UIO_OUT across', SLOT, 'ticks, SHA256', digest)
    print('PASS', len(b), 'ticks, four peers x 16 pulses per window')


if __name__ == '__main__':
    main()
