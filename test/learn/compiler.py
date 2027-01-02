# SPDX-License-Identifier: Apache-2.0
"""Compile I2C reads from sigrok .sr files to a complete Atlas program on stdout."""
from pathlib import Path
from zipfile import BadZipFile
import argparse
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from capture import decode, first
from fixture import join

HEADER = """\
.lane F 8
.pin SCL UIO3
.pin SDA UIO5
TEST SCL HIGH 1
WAIT SDA LOW 16
TEST SCL HIGH 1"""

ROUTINES = """\
refuse:
LDX 0xff
fill:
RX_X
JLAST done
NEXT
JMP fill

# Called with the write ACK still asserted.
restart:
PIN SDA HIGH 1
WAIT SCL HIGH 16
TEST SDA HIGH 1
WAIT SDA LOW 16
TEST SCL HIGH 1
receive:
CAP SCL HIGH SDA EDGE 16
LOOP 8 receive
X_RX
RET

ack:
WAIT SCL LOW 16
PIN SDA LOW 1
WAIT SCL HIGH 16
WAIT SCL LOW 16
RET

# The previous ACK stays low until SEND sets the first bit.
emit:
RX_X
X_PAYLOAD
X_XOR_RX
TX_X
shift:
SEND SDA MSB 1
WAIT SCL HIGH 16
WAIT SCL LOW 16
LOOP 8 shift
PIN SDA HIGH 1
WAIT SCL HIGH 16
JLAST final
TAKE SDA MSB 1
J1 stop
WAIT SCL LOW 16
RX_X
NEXT
RET

final:
TEST SDA HIGH 1
stop:
WAIT SCL LOW 16
WAIT SCL HIGH 16
TEST SDA LOW 1
WAIT SDA HIGH 16
TEST SCL HIGH 1
RX_X
pad:
JLAST done
NEXT
JMP pad
done:
HALT
"""


def learn(rows):
    table = {}
    for row in rows:
        for item in row.get('picks', []):
            addr, command, data = decode(item['runs'])
            key = addr, command
            if len(data) > len(table.get(key, b'')):
                table[key] = data
    if not table:
        raise ValueError('no eligible reads')
    return table


def patch(template, data):
    """Queue eight bytes. DATA can be a shorter reply ending in an early NACK."""
    if not 1 <= len(data) <= len(template) <= 8:
        raise ValueError('response length')
    mask = bytes(a ^ b for a, b in zip(template, data))
    return bytes(8-len(template)) + mask + bytes(len(template)-len(data))


def compile_table(table):
    """Factor common address/command prefixes. None denotes a repeated START."""
    tree = {}
    for (addr, command), data in sorted(table.items()):
        request = ([2*addr, *command, None] if command else []) + [2*addr+1]
        node = tree
        for v in request[:-1]:
            node = node.setdefault(v, {})
        node[request[-1]] = data

    code = [HEADER]
    def generate(node, prefix):
        if None in node:
            if len(node) != 1:
                raise ValueError('ambiguous command lengths')
            code.append('CALL restart')
            node = node[None]
        else:
            code.append('CALL receive')
        prior = 0
        for v in node:
            # X is the received byte XOR the previous candidate.
            code.extend([f'XORI 0x{prior ^ v:02x}', f'JXZ {prefix}_{v:02x}'])
            prior = v
        code.append('JMP refuse')
        for v, child in node.items():
            label = f'{prefix}_{v:02x}'
            code.extend(['', label+':', 'CALL ack'])
            if isinstance(child, dict):
                if None not in child:
                    code.append('PIN SDA HIGH 1')
                generate(child, label)
            else:
                # X is zero on match. Right-align payloads so JLAST marks
                # the last reply byte, irrespective of template length.
                if len(child) < 8:
                    code.extend(['RX_X', f'CALL skip{8-len(child)}'])
                for byte in child:
                    code.extend([f'LDX 0x{byte:02x}', 'CALL emit'])
                code[-1] = 'JMP emit'

    generate(tree, 'on')
    code.append('')
    skip = max(8-len(data) for data in table.values())
    if skip:
        for i in range(skip, 0, -1):
            code.extend([f'skip{i}:', 'NEXT'])
        code.append('RET')
    code.extend(['', ROUTINES])
    return join({'F': '\n'.join(code)})


def saved():
    return json.loads((HERE/'windows.json').read_bytes())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('captures', nargs='*', type=Path, help='default: saved excerpts')
    cli.add_argument('--image', type=Path, help='also write a new binary image')
    cli.add_argument('--reply', nargs=3, metavar=('ADDR', 'COMMAND', 'DATA'),
                     help='show the eight host bytes for this reply (hex, - for direct)')
    args = cli.parse_args()
    try:
        rows = [first(p) for p in args.captures] if args.captures else saved()
        for p, row in zip(args.captures, rows):
            if 'miss' in row:
                cli.error(f'{p} has no eligible read ({row["miss"]})')
        table = learn(rows)
        source, (image, listing) = compile_table(table)
        if args.reply:
            addr, command, data = args.reply
            key = int(addr, 16), b'' if command == '-' else bytes.fromhex(command)
            if key not in table:
                cli.error('unknown address/command')
            mask = patch(table[key], bytes.fromhex(data))
            print('Queue on F:', mask.hex(' '), file=sys.stderr)
        if args.image:
            with args.image.open('xb') as out:
                out.write(image)
    except (ValueError, OSError, BadZipFile, KeyError) as exc:
        cli.error(str(exc))
    print(source, end='')
    print(listing['banks']['F']['used'], 'words on F', file=sys.stderr)
    for (addr, cmd), data in sorted(table.items()):
        print(f'{addr:02x} {cmd.hex() or "-"} -> {data.hex()}', file=sys.stderr)


if __name__ == '__main__':
    main()
