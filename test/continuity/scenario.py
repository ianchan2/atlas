"""Construct one pin schedule. The Atlas host sends no register data."""
from pathlib import Path

from fixture import Bench, host, join

HERE = Path(__file__).resolve().parent
I2C = HERE.parents[1] / 'examples/extensions/i2c_target/F.asm'
# Dedicated TX, open-drain busy indicator, then 8 bytes in transmission order.
PEERS = {
    'A': (1, 0, '5500a3b408f01c2a'),
    'B': (4, 4, '8117c6356b91ee09'),
    'C': (6, 6, '20ec3785cf720ab6'),
    'D': (7, 2, 'ff9a0264e83341be'),
    'E': (5, 1, '317699db62ea0583'),
}
PERIOD = 3333     # 8 MHz / 3333 = 2400.24 baud
LISTEN = 1 << 18
DEPEND = 1 << 19


def uart(lane, tx, pad):
    return f""".lane {lane}
PAYLOAD
PIN UIO{pad} LOW 1
PIN UO{tx} LOW 1
DELAY {PERIOD - 1}
bits:
SEND UO{tx} LSB 1
DELAY {PERIOD - 3}
LOOP 8 bits
DELAY 1
PIN UO{tx} HIGH 1
DELAY {PERIOD - 1}
PIN UIO{pad} HIGH 2
HALT
"""


def i2c(b, write=None):
    # SCL 100 kHz. Release at the start of an ACK cell. Wait until the
    # target has turned around before driving the next controller bit.
    previous = 0

    def cell(value):
        nonlocal previous
        hold = 1 if value is None else 12
        b.tick(hold, outside=0xd7 | previous << 5)
        previous = 1 if value is None else value
        b.tick(42 - hold, outside=0xd7 | previous << 5)
        b.tick(38, outside=0xdf | previous << 5)

    def byte(data):
        for i in reversed(range(8)):
            cell(None if data is None else data >> i & 1)
        cell(None)

    b.tick(48)
    b.tick(40, outside=0xdf)     # START
    byte(0xa5 if write is None else 0xa4)
    byte(write)
    b.tick(12, outside=0xd7 | previous << 5)
    b.tick(30, outside=0xd7)
    b.tick(40, outside=0xdf)
    b.tick(48)                   # STOP


def hdq(b, action, mask):
    def send(value, count=8):
        for i in range(count):
            low = 320 if value >> i & 1 else 960
            b.tick(low, outside=0xdf)
            b.tick(1680 - low)

    def brk():
        b.tick(1760, outside=0xdf)
        b.tick(440)

    b.tick(48)
    brk()
    if action == 'foreign write':
        send(0xac)
        send(0x6b)
    elif action == 'foreign read':
        send(0xad, 3)             # Interrupt a partial command
        brk()
        send(0x2c)
        b.tick(8 * 1680)
    elif action == 'write':
        send(0xad)
        for i in range(8):
            b.tick(320, outside=0xdf)
            b.rate = DEPEND | i << 20 | (mask >> i & 1) << 23
            b.tick(640)           # pins.sv drives from the observed reply
            b.rate = 0
            b.tick(720)
    else:
        if action == 'recover':
            send(0xad)
            send(0x96, 4)         # Interrupt a write halfway through the data
            brk()
        send(0x2d)
        b.rate = LISTEN if action == 'recover' else 0
        b.tick(8 * 1680)
        b.rate = 0
    b.tick(48)


def build(pair):
    peers = {k: uart(k, tx, pad) for k, (tx, pad, _) in PEERS.items()}
    _, (cold, old) = join({**peers, 'F': I2C.read_text()})
    _, (new, listing) = join({**peers, 'F': (HERE / 'HDQ.asm').read_text()})
    bank = host.extract_bank('F', cold, new)
    assert cold[:-512] == new[:-512]
    assert (old['banks']['F']['used'], listing['banks']['F']['used']) == (46, 48)

    # Reuse the fixture's low 18 input bits. The custom bench fixes 8 MHz.
    b = Bench(60)
    b.boot(cold)
    starts = {}
    for i in range(8):
        for lane, (_, _, packet) in PEERS.items():
            ack = b.cmd(host.transaction(lane, tx=bytes.fromhex(packet)[i]), snapshot=0x800)
            starts.setdefault(lane, ack + 5)
    spans = {}
    switches = {}

    def job(label, value, driver, *args):
        arm = b.cmd(host.transaction('F', tx=0), snapshot=0x800)
        start = len(b)
        driver(b, *args)
        spans[label] = (start, len(b))
        done = b.cmd(host.transaction('F', pop=True), byte=value)
        assert done - arm < 65536

    def change(label, status):
        # Verify drain, then pause, replace or roll back, read diagnostics
        # from the cache and resume. The corrupt frame flips only a tag bit.
        b.cmd(host.transaction('F', pop=True), snapshot=0x800)
        pause = b.cmd(host.debug('F', 'pause'))
        first = len(b)
        if label == 'reject':
            s = host.replacement('F', bank)
            b._exchange(s[:-1] + str(1 - int(s[-1])), 'swap',
                        lane='F', bank=bank.hex(), refused=True)
        elif label == 'install':
            b.replace('F', bank)
        else:
            b.cmd(host.rollback('F'))
        end = len(b)
        b.cmd(host.diagnostic('F'))
        b.cmd(host.transaction('F'), snapshot=status)
        resume = b.cmd(host.debug('F', 'resume'))
        switches[label] = (pause, first, end, resume)

    begin = len(b)
    if pair is not None:
        first, mask = pair
        last = first ^ mask
        job('seed', first, i2c, first)
        change('reject', 5)
        job('survivor', first, i2c)
        change('install', 0x35)
        for action, result in [('foreign write', 0), ('foreign read', 0),
                               ('recover', first), ('write', last), ('read', last)]:
            job(action, result, hdq, action, mask)
        change('rollback', 5)
        job('restored', last, i2c)
        b.cmd(host.transaction('F', pop=True), snapshot=0x800)
        b.cmd(host.diagnostic('F'))
        b.cmd(host.transaction('F'), snapshot=5)

    # In the control, leave F and the host quiet through the whole interval.
    finish = min(starts.values()) + 8 * (10 * PERIOD + 7)
    assert len(b) < finish
    b.tick(max(starts.values()) + 8 * (10 * PERIOD + 7) + 32 - len(b))
    end = len(b)
    for lane in PEERS:
        for _ in range(8):
            b.cmd(host.transaction(lane, pop=True), byte=0)
        b.cmd(host.transaction(lane, pop=True), snapshot=0x800)
    return b, starts, spans, switches, (begin, end)
