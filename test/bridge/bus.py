# SPDX-License-Identifier: Apache-2.0
"""Run a TMC-API process and check every nonserial wrapper output at 60 MHz."""
from array import array
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import tempfile

from examples.extensions.run import verify
from interop.transport import DRIVER, pipe
from interop.case import BIT, datagram, uart

PAD = 1 << 5
ENABLE = PAD << 8
IDLE = 0xf20000
PEERS = 0xfed7d7  # UO1–7 plus data and enables for all pads except UIO3 and UIO5
LANES = 'ABCDE'


@contextmanager
def driver(source, seeded):
    if not source:
        yield None
        return
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in DRIVER:
            shutil.copyfile(source/name, root/name)
        verify(root, DRIVER)
        shutil.copyfile(Path(__file__).with_name('client.c'), root/'client.c')
        subprocess.run(['cc', '-std=c11', 'TMC2209.c', 'client.c', '-o', 'client'],
                       cwd=root, check=True)
        with pipe(root, ['./client', 'seed' if seeded else 'cold']) as client:
            yield client


def send(client, line):
    if client:
        client.stdin.write(line)
        client.stdin.flush()


def command(client, write=None):
    expected = datagram(1, 0x80 if write is not None else 0, write)
    if not client:
        return expected
    actual = bytes.fromhex(client.stdout.readline())
    if actual != expected:
        raise ValueError(f'driver sent {actual.hex()}, expected {expected.hex()}')
    return actual


def transfer(bench, at, packet):
    for byte in packet:
        for bit in uart(byte):
            bench.overlay(at, BIT, pad_mask=PAD, outside=PAD if bit else 0)
            at += BIT
    return at + 8*BIT


def decode(raw, start):
    """Read UIO5 at the centers of actual 8N1 cells before resuming the client."""
    bits = raw[start + BIT//2:start + 80*BIT:BIT]
    assert len(bits) == 80 and all(v & ENABLE for v in bits)
    assert all(not v & PAD for v in bits[::10]) and all(v & PAD for v in bits[9::10])
    return bytes(sum(bool(bits[10*i+1+k] & PAD) << k for k in range(8)) for i in range(8))


def pace(bench, anchor, n):
    """Separate training pulses of different widths give all five the same reply tick."""
    jobs = []
    for i in range(5):
        w = 24 + 8*((n + 2*i) % 12)
        t = anchor - 12*w
        value = ((i+1)*37 ^ n*53) & 255
        skew = (3*i + 2*n) % 7 - 3

        def low(start, length):
            if i == 4:
                bench.overlay(start, length, pad_mask=2)
            else:
                bench.overlay(start, length, ui_mask=(8, 32, 128, 64)[i])

        low(t, w + skew)
        for j in range(8):
            if not value & (1 << (7-j if i%2 == 0 else j)):
                low(t+(2+j)*w, w)
        jobs.append((i, t, w, value))
    return jobs


def expected(length, jobs, pulse, reads):
    gold = array('I', [IDLE])*length
    for lane, t, w, value in jobs:
        reply = value ^ (53, 82, 111, 140, 169)[lane]
        mask = 1 << (17, 20, 22, 23, 21)[lane]
        bits = f'{reply:08b}'
        for index, bit in enumerate('0' + (bits if lane%2 else bits[::-1])):
            if bit == '0':
                first = t + (12+index)*w
                for k in range(first, first+w):
                    gold[k] &= ~mask

    if pulse:
        # Draw profile 67, MSB first. The open-drain latch is always low.
        t, value = pulse
        for width in [32] + [8 if b == '1' else 24 for b in f'{value:08b}']:
            for k in range(t, t+width):
                gold[k] |= ENABLE
            t += 32

    for start, value in reads:
        t = start
        bits = [bit for byte in datagram(255, 0, value) for bit in uart(byte)]
        for bit in bits + [1]*4:
            for k in range(t, t+BIT):
                gold[k] |= ENABLE | (PAD if bit else 0)
            t += BIT
        gold[t] |= PAD  # One released clock before MODE OD clears the latch.
    return gold


def check(raw, gold):
    assert len(raw) == len(gold)
    for tick, (sample, wanted) in enumerate(zip(raw, gold)):
        if sample & 0xfeffff != wanted:
            raise ValueError(f'clock {tick} saw {sample & 0xfeffff:06x}, expected {wanted:06x}')


def controls(raw, gold, anchor, first_read):
    for at, mask in [(anchor, 1 << bit) for bit in (17, 20, 22, 23, 21, 13)] + [
            (first_read + 84*BIT, ENABLE)]:
        raw[at] ^= mask
        try:
            check(raw, gold)
        except ValueError as error:
            assert str(error).startswith(f'clock {at} ')
        else:
            raise AssertionError('missed changed pin')
        raw[at] ^= mask
