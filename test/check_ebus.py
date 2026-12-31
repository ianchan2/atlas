"""Check the five incoming eBUS SYN characters in a collection.py build directory."""
import argparse
import json
from pathlib import Path


def check(folder):
    bounds = json.loads((folder / 'boundaries.json').read_text())
    offset, t0 = bounds[14]
    end, t1 = bounds[15]
    with (folder / 'stim.txt').open('rb') as stream:
        stream.seek(offset)
        rows = stream.read(end - offset).splitlines()
    select, data = bytearray(), bytearray()
    for row in rows:
        rate, count, value = row.split()
        n, pins = int(count), int(value, 16)
        if int(rate) != 1 or not 0 < n <= 597735 - len(data):
            raise ValueError('unexpected image 15 clock or run length')
        if len(data) < 446815 and len(data) + n > 228114 and pins >> 8 != 1:
            raise ValueError('unexpected enable or loopback state')
        select.extend(bytes([(pins >> 2) & 1]) * n)
        data.extend(bytes([(pins >> 7) & 1]) * n)
    if len(data) != t1 - t0 or len(data) != 597735:
        raise ValueError('wrong image 15 duration')

    # UI2 rises five ticks before first issue. The next host frame follows
    # the 43,500-tick observation window and 16 idle ticks. UI7 is idle high.
    cursor = 0
    for start in (228119, 271914, 315709, 359504, 403299):
        lo, hi = start - 5, start + 43500 + 16
        if select[lo - 1] or select[hi] or 0 in select[lo:hi]:
            raise ValueError(f'host boundary changed at job {start}')
        syn = start + 32
        if 0 in data[cursor:syn]:
            raise ValueError(f'unexpected UI7 activity before {syn}')
        bits = []
        for i in range(10):
            k = syn + i * 417
            bit = data[k + 208]
            if data.count(bit, k, k + 417) != 417:
                raise ValueError(f'unstable UI7 cell at {k}')
            bits.append(bit)
        value = sum(b << i for i, b in enumerate(bits[1:9]))
        if bits[0] or not bits[9] or value != 0xAA:
            raise ValueError(f'UI7 at {syn} gave {value:02X} with framing {bits[0]}/{bits[9]}')
        print(f'image 15  job {start}  UI7 {syn}  SYN {value:02X}')
        cursor = syn + 4170
    if 0 in data[cursor:]:
        raise ValueError('unexpected UI7 activity after final SYN')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    check(parser.parse_args().build)
