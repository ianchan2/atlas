"""Reproduce the selection locally. Read source bytes without importing third-party code."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

DRAW = Path(__file__).resolve().with_name('draw.txt')
ALL = '3b3b875989ddc75a0dc4ba6401095ee57e9fb29dd6780f0b04caaa22ef28f76c'
FIRST = '47b418297eb8e4b04e06264c2c436d556a9726db5d0b99ff5e5b10e85818ffdc'


def ranked(directory):
    rows = []
    for header in directory.glob('*.h'):
        path = header.with_suffix('.cpp')
        if not path.is_file() or 'Benewake' in path.name or 'NMEA' in path.name:
            continue
        if re.search(rb':\s*public\s+AP_RangeFinder_Backend_Serial\b', header.read_bytes()):
            rows.append(f'{sha256(path.read_bytes()).hexdigest()}  {path.name}\n')
    return ''.join(sorted(rows)).encode('ascii')


def check(directory=None):
    data = DRAW.read_bytes()
    if directory is not None and ranked(directory) != data:
        raise ValueError('source directory does not reproduce draw.txt')
    rows = data.splitlines(keepends=True)
    selected = b''.join(rows[:6])
    if len(rows) != 12 or sha256(data).hexdigest() != ALL or sha256(selected).hexdigest() != FIRST:
        raise ValueError('changed draw')
    return selected.decode()


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('directory', type=Path, help='ArduPilot libraries/AP_RangeFinder at Copter-4.5.7')
    print(check(cli.parse_args().directory), end='')
