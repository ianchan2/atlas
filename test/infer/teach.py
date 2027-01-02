# SPDX-License-Identifier: Apache-2.0
"""Compile a Draw register from clean digital edge captures and stimulus bytes."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE.parent / 'draw')]
from fixture import join
from language import lane_source

LANES = 'ABCDEF'


class Ambiguous(ValueError):
    """More than one legal explanation."""


class Inconsistent(ValueError):
    """No legal explanation."""


def validate(rows):
    if type(rows) is not list or not rows:
        raise ValueError('expected a nonempty list of captures')
    for n, r in enumerate(rows, 1):
        if type(r) is not dict or set(r) != {'x', 'request', 'reply'}:
            raise ValueError(f'capture {n} needs exactly x, request, reply')
        if type(r['x']) is not int or not 0 <= r['x'] <= 255:
            raise ValueError(f'capture {n} needs an integer byte x')
        for key in ('request', 'reply'):
            v = r[key]
            if (type(v) is not list or len(v) % 2 or
                    any(type(t) is not int or t < 0 for t in v) or
                    any(a >= b for a, b in zip(v, v[1:]))):
                raise ValueError(f'capture {n} needs ordered pairs of {key} edge ticks')
        if not r['request']:
            raise ValueError(f'capture {n} lacks a request')


# Exact levels over quarters of a cell. Missing transitions inside a run
# convey information, including high data merged into the trailing idle.
SYMBOLS = ({'0000': '0', '1111': '1'},
           {'0001': '0', '0111': '1'},
           {'1100': '0', '0011': '1'})


def decode(edges, width, coding, prefix, nbits):
    quarter = width // 4
    length = len(prefix) + 4 * nbits
    line = ['1'] * length
    for a, b in zip(edges[::2], edges[1::2]):
        start, tail = divmod(a - edges[0], quarter)
        stop, extra = divmod(b - edges[0], quarter)
        if tail or extra or stop > length:
            return None
        line[start:stop] = ['0'] * (stop - start)
    levels = ''.join(line)
    if not levels.startswith(prefix):
        return None
    try:
        return ''.join(SYMBOLS[coding][levels[j:j+4]]
                       for j in range(len(prefix), length, 4))
    except KeyError:
        return None


def byte(bits, lsb):
    return int(bits[::-1] if lsb else bits, 2)


def input_fits(rows, T):
    for coding in range(3):
        bits = [decode(r['request'], T, coding, '00001111', 16) for r in rows]
        if None in bits:
            continue
        for lsb in (0, 1):
            if any(byte(b[:8], lsb) != r['x'] for r, b in zip(rows, bits)):
                continue
            # A reply fixes the check constant. Silence rules that constant out.
            checks = set(range(256))
            for r, b in zip(rows, bits):
                c = r['x'] ^ byte(b[8:], lsb)
                if r['reply']:
                    checks.intersection_update((c,))
                else:
                    checks.discard(c)
            for check in sorted(checks):
                yield dict(T=T, input=coding, lsb_in=lsb, check=check)


def output_fits(answered, T):
    gaps = {r['reply'][0] - r['request'][0] - 20*T for r in answered}
    if len(gaps) != 1 or not 0 <= min(gaps) <= 63:
        return
    for S in range(24, 65, 8):
        for coding in (0, 1):
            bits = [decode(r['reply'], S, coding, '0000', 8) for r in answered]
            if None in bits:
                continue
            for lsb in (0, 1):
                last = 0
                salts = set()
                for r, b in zip(answered, bits):
                    salts.add(byte(b, lsb) ^ r['x'] ^ last)
                    last = r['x']
                if len(salts) == 1:
                    yield dict(S=S, output=coding, lsb_out=lsb,
                               gap=min(gaps), salt=salts.pop())


def infer(rows):
    """Return the unique profile, or refuse before generating any firmware."""
    validate(rows)
    first = rows[0]['request']
    T = first[1] - first[0]
    if T not in range(32, 97, 8):
        raise Inconsistent('inconsistent request preamble')
    inputs = list(input_fits(rows, T))
    if not inputs:
        raise Inconsistent('inconsistent requests, stimuli or check decisions')
    answered = [r for r in rows if r['reply']]
    if not answered:
        raise Ambiguous('ambiguous format, no replies')
    outputs = list(output_fits(answered, T))
    if not outputs:
        raise Inconsistent('inconsistent reply timing, coding or register history')
    count = len(inputs) * len(outputs)
    if count != 1:
        raise Ambiguous(f'ambiguous format, {count} candidates. Try fresh 0x41 then 0x83')
    return {**inputs[0], **outputs[0]}


def firmware(profiles):
    """Assemble any subset of lanes on the default map. The rest halt."""
    return join({lane: lane_source(LANES.index(lane), p) for lane, p in profiles.items()})


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate JSON key')
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captures', type=Path, nargs='+',
                        help='one JSON file per lane, each starting from reset')
    parser.add_argument('--lanes', help='distinct lane letters in file order (default A, AB, ...)')
    parser.add_argument('--out', type=Path, help='create directory for boot.asm and boot.bin')
    args = parser.parse_args()
    count = len(args.captures)
    lanes = LANES[:count] if args.lanes is None else args.lanes
    if len(lanes) != count or len(set(lanes)) != count or not set(lanes) <= set(LANES):
        parser.error('choose one distinct letter A through F per capture file')
    learned = {}
    for lane, path in zip(lanes, args.captures):
        try:
            rows = json.loads(path.read_bytes(), object_pairs_hook=unique_keys)
            learned[lane] = infer(rows)
        except (ValueError, OSError) as e:
            parser.error(f'{path} ({lane}): {e}')
    try:
        source, (image, listing) = firmware(learned)
        if args.out:
            args.out.mkdir()
            (args.out / 'boot.asm').write_text(source, encoding='ascii')
            (args.out / 'boot.bin').write_bytes(image)
    except (ValueError, OSError) as e:
        parser.error(str(e))
    words = {lane: listing['banks'][lane]['used'] for lane in lanes}
    print(json.dumps(dict(profiles=learned, words=words, sha256=listing['sha256']), sort_keys=True))


if __name__ == '__main__':
    main()
