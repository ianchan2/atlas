# SPDX-License-Identifier: Apache-2.0
"""Check a single-wire register exchange on Atlas A, one driver callback at a time."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from examples.extensions.run import headers, verify
from fixture import Bench, host, join, receive
from transport import driver, simulator

BIT = 120
IDLE = 0xf20000
# Callback order in client.c. Each entry gives the node, register and optional
# write value expected from the client. Corruption occurs after that check.
PLAN = [
    ('version',      1, 6, None),
    ('seed',         1, 0, 0x41),
    ('shaft-read',   1, 0, None),
    ('shaft-set',    1, 0, 0x49),
    ('shaft-check',  1, 0, None),
    ('write-crc',    1, 0, 0x6f),
    ('preserved',    1, 0, None),
    ('other-node',   2, 0, None),
    ('unsupported',  1, 1, None),
    ('read-crc',     1, 0, None),
    ('bad-stop',     1, 0, 0x7a),
    ('after-fault',  1, 0, None),
    ('reply-crc',    1, 0, None),
    ('retry',        1, 0, None),
    ('wide',         1, 0, 0x141),
    ('spread-read',  1, 0, None),
    ('spread-set',   1, 0, 0x4d),
    ('clear-read',   1, 0, None),
    ('shaft-clear',  1, 0, 0x45),
    ('final',        1, 0, None),
]


def crc8(body):
    crc = 0
    for byte in body:
        for i in range(8):
            feedback = (crc >> 7) ^ (byte >> i & 1)
            crc = (crc << 1 & 255) ^ (7 if feedback else 0)
    return crc


def datagram(node, register, value=None):
    body = bytes([5, node, register])
    if value is not None:
        body += value.to_bytes(4, 'big')
    return body + bytes([crc8(body)])


def predict(request, config, bad_stop):
    """Reference the register contract using exactly the bytes driven on UIO0."""
    if bad_stop:
        return 2, b'', config
    rejected = 0xee, b'', config
    if request[:2] != bytes([5, 1]) or crc8(request[:-1]) != request[-1]:
        return rejected
    reg = request[2]
    if len(request) == 8 and reg == 0x80 and not any(request[3:6]):
        return ord('W'), b'', request[6]
    if len(request) == 4 and reg in (0, 6):
        value = config if reg == 0 else 0x21000004
        return ord('R'), datagram(255, reg, value), config
    return rejected


def uart(byte):
    return [0, *(byte >> i & 1 for i in range(8)), 1]


def damage(data):
    return data[:-1] + bytes([data[-1] ^ 1])


def drive(bench, number, request, status, bad_stop):
    # One credit, unrelated to the transaction. Vary start phase and byte gaps.
    ack = bench.cmd(host.transaction('A', tx=(number*43) % 256))
    first = ack + 120 + (47*number) % 320
    bench.tick(18000)
    tick = first
    for i, byte in enumerate(request):
        bits = uart(byte)
        if bad_stop and i == len(request)-1:
            bits[-1] = 0
        for bit in bits:
            bench.overlay(tick, BIT, pad_mask=1, outside=bit)
            tick += BIT
        end = tick
        tick += (number*i*7) % 37

    bench.cmd(host.transaction('A', pop=True), byte=status, error=status == 2)
    bench.cmd(host.transaction('A', pop=True))
    if status == 2:
        bench.cmd(host.service('A', 9))  # Drained, clear stopped fault.
    return first, end + 8*BIT


def check_pins(raw, base, start, expected):
    # UO0 is the serial host reply. Check it separately via headers and receive.
    levels = [bit for byte in expected for bit in uart(byte)]
    stop = start + 80*BIT
    release = stop + 4*BIT
    for index, sample in enumerate(raw):
        tick = base + index
        required = IDLE
        if expected and start <= tick < release:
            high = tick >= stop or levels[(tick-start)//BIT]
            required |= 0x100 | int(high)
        elif expected and tick == release:
            required |= 1  # Data latch still high for the first released tick.
        observed = sample & 0xfeffff
        if observed != required:
            raise ValueError(f'clock {tick} expected {required:06x}, got {observed:06x} outside UO0')

    if not expected:
        return b''
    # Sample physical reply data at bit centers for the real client.
    wire = raw[start-base+BIT//2:stop-base:BIT]
    return bytes(sum((wire[10*i+1+j] & 1) << j for j in range(8)) for i in range(8))


def controls(raw, base, start, expected):
    # Flip one data sample, drop enable on a high, and hold enable one extra
    # clock at release. The last two leave the pulled-up bus level unchanged.
    for tick, bit in [(start+2*BIT, 0), (start+BIT, 8), (start+84*BIT, 8)]:
        raw[tick-base] ^= 1 << bit
        try:
            check_pins(raw, base, start, expected)
        except ValueError as error:
            assert str(error).startswith(f'clock {tick} ')
        else:
            raise AssertionError(f'missed pin corruption at {tick}')
        raw[tick-base] ^= 1 << bit


def exercise(folder, model, kit, source):
    folder.mkdir()
    trace = folder/'out.hex'
    if model == 'saved':
        trace.write_bytes(gzip.decompress((HERE/'pins.hex.gz').read_bytes()))

    bench = Bench(60)
    _, (image, report) = join({'A': (HERE/'node.asm').read_text()})
    bench.boot(image)
    config = 0
    previous = 0
    records = []
    empty = []
    with driver(folder, source) as client, simulator(folder, model, kit) as advance:
        for i, (label, node, reg, value) in enumerate(PLAN):
            proposal = datagram(node, reg | (128 if value is not None else 0), value)
            request = bytes.fromhex(client.stdout.readline()) if client else proposal
            assert request == proposal, (label, request.hex(), proposal.hex())
            if label in ('read-crc', 'write-crc'):
                request = damage(request)

            bad_stop = label == 'bad-stop'
            status, expected, config = predict(request, config, bad_stop)
            # receive() excludes the cold load. Check the second POP of each job.
            empty.append(len(bench.calls) + 1)
            first, start = drive(bench, i, request, status, bad_stop)
            if i == len(PLAN)-1:
                bench.tick(12, enable=False, rst_n=False)
            advance(bench.stim)
            with trace.open('rb') as f:
                f.seek(7*previous)
                raw = [int(row, 16) for row in f.read(7*(len(bench)-previous)).splitlines()]
            assert len(raw) == len(bench)-previous, 'truncated trace'
            reply = check_pins(raw, previous, start, expected)
            assert reply == expected
            if label == 'version':
                controls(raw, previous, start, expected)
            delivered = damage(reply) if label == 'reply-crc' else reply
            if client:
                client.stdin.write((delivered.hex() or '-') + '\n')
                client.stdin.flush()
            records.append([label, first, request.hex(), start if expected else '-',
                            reply.hex() or '-', delivered.hex() or '-', f'{status:02x}'])
            previous = len(bench)

    bench.save(folder)
    headers(folder, trace)
    responses = receive(folder, trace)
    assert all(not responses[index]['rx_granted'] for index in empty)
    with (folder/'exchanges.csv').open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['case', 'start', 'request', 'reply_start', 'reply', 'to_client', 'host'])
        writer.writerows(records)
    verify(folder, json.loads((HERE/'capture.json').read_bytes()))
    assert trace.read_bytes() == gzip.decompress((HERE/'pins.hex.gz').read_bytes())
    assert (folder/'exchanges.csv').read_bytes() == (HERE/'exchanges.csv').read_bytes()
    print(f"{model} {len(bench)} clocks, {report['banks']['A']['used']} words, "
          f"{len(PLAN)} transfers, {sum(row[4] != '-' for row in records)} replies, "
          f"{len(empty)} empty follow-ups, 3 pin controls, "
          f"{'TMC-API' if source else 'Python'} PASS", flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    fresh = cli.add_mutually_exclusive_group()
    fresh.add_argument('--rtl', action='store_true', help='run RTL with lab SRAM')
    fresh.add_argument('--kit', type=Path, help='IHP libs.ref for RTL and functional gates')
    cli.add_argument('--driver', type=Path, help='directory holding the three pinned TMC-API files')
    cli.add_argument('--out', type=Path, help='new directory for fresh results')
    args = cli.parse_args()
    if bool(args.kit or args.rtl) != bool(args.out):
        cli.error('supply --out with --rtl or --kit, or omit both for saved replay')
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        if args.out:
            root = args.out.resolve()
            root.mkdir()
        kit = args.kit.resolve(strict=True) if args.kit else None
        modes = ('rtl', 'gate') if kit else ('rtl',) if args.rtl else ('saved',)
        for model in modes:
            exercise(root/model, model, kit, args.driver)


if __name__ == '__main__':
    main()
