# SPDX-License-Identifier: Apache-2.0
"""Take the first direct and first combined I2C read in each selected sigrok file."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json
import re
import sys

FAMILIES = ('melexis_mlx90614', 'microchip_mcp23017', 'nxp_pca9571',
            'rohm_bh1750', 'rtc_dallas_ds1307', 'rtc_dallas_ds3231',
            'sensirion_sht2x', 'sensirion_sht3x', 'ti_tca6408a')
LIMIT = 16_000_000


def samples(path):
    """Read at most LIMIT samples, without extracting archive members."""
    with ZipFile(path) as z:
        fields = dict(re.findall(r'(?m)^\s*(\w+)[ \t]*=[ \t]*([^\n]+)',
                                 z.read('metadata').decode()))
        unit = int(fields['unitsize'])
        rate = re.fullmatch(r'(\d+) (kHz|MHz)', fields.get('samplerate', ''))
        if not rate:
            raise ValueError('missing or unsupported samplerate')
        hz = int(rate[1]) * (1000 if rate[2] == 'kHz' else 1000000)
        probes = {v: int(k[5:])-1 for k, v in fields.items() if k.startswith('probe')}
        if 'SCL' in probes and 'SDA' in probes:
            clock, data = probes['SCL'], probes['SDA']
        elif 'CLK' in probes and 'DATA' in probes:
            clock, data = probes['CLK'], probes['DATA']
        elif path.parent.name == 'melexis_mlx90614':
            clock, data = 5, 7  # Probe 6 and probe 8 in this directory's README.
        else:
            raise ValueError('unlabeled channels')
        if unit not in (1, 2) or not 0 <= min(clock, data) < max(clock, data) < 8:
            raise ValueError('need distinct low-byte probes')
        table = bytes((v >> clock & 1) | ((v >> data & 1) << 1) for v in range(256))
        names = ['logic-1'] if 'logic-1' in z.namelist() else [
            'logic-1-'+str(i+1) for i in range(sum(n.startswith('logic-1-') for n in z.namelist()))]
        buf = bytearray()
        for name in names:
            with z.open(name) as stream:
                buf.extend(stream.read((LIMIT-len(buf))*unit)[::unit].translate(table))
            if len(buf) == LIMIT:
                break
    return buf, dict(hz=hz, scl=clock, sda=data, scanned=len(buf))


def windows(buf):
    """Yield segments from one idle sample through a STOP, including any Sr."""
    runs = []
    prev = None
    clipped = False
    for m in re.finditer(b'\x00+|\x01+|\x02+|\x03+', buf):
        new = buf[m.start()]
        # A clean maximum-size transaction takes under 350 runs. Do not
        # let a noisy or unterminated trace accumulate unbounded tuples.
        if clipped:
            clipped = (prev, new) != (1, 3)
        elif prev == 3 and new == 1 and not runs:
            start = m.start()
            runs = [(3, 1)]
        if runs:
            if prev == 1 and new == 3:
                yield start, runs + [(3, 1)]
                runs = []
            else:
                runs.append((new, m.end()-m.start()))
                if len(runs) > 512:
                    runs = []
                    clipped = True
        prev = new


def decode(runs):
    """Extract (7-bit address, command bytes, returned bytes) from clock edges."""
    if runs[0][0] != 3 or runs[1][0] != 1 or runs[-2][0] != 1 or runs[-1][0] != 3:
        raise ValueError('not START through STOP')
    parts = []
    bits = []
    prev = 1
    for state, length in runs[2:]:
        if length < 1 or state not in range(4):
            raise ValueError('invalid run')
        if prev & state & 1 and prev != state:
            # Exclude the extra rise preparing STOP or repeated START.
            if len(bits) % 9 != 1 or bits[-1] != prev >> 1:
                raise ValueError('incomplete byte')
            bits.pop()
            octets = bytes(sum(bits[i+j] << (7-j) for j in range(8))
                           for i in range(0, len(bits), 9))
            parts.append((octets, bits[8::9]))
            bits = []
        elif state & 1 and not prev & 1:
            if (state ^ prev) & 2:
                raise ValueError('SDA changes at SCL rise')
            bits.append(state >> 1)
        prev = state
    frame, acks = parts[-1]
    if len(parts) > 2 or not 2 <= len(frame) <= 9 or not frame[0] & 1:
        raise ValueError('outside read subset')
    if not 8 <= frame[0] >> 1 < 0x78 or acks != [0]*(len(frame)-1)+[1]:
        raise ValueError('reserved address or ACK sequence')
    command = b''
    if len(parts) == 2:
        request, acks = parts[0]
        if not 2 <= len(request) <= 3 or request[0] != frame[0]-1 or any(acks):
            raise ValueError('unsupported command')
        command = request[1:]
    return frame[0] >> 1, command, frame[1:]


def first(path):
    try:
        buf, row = samples(path)
    except ValueError as e:
        return dict(miss=str(e))
    reasons = {}
    picks = {}
    for start, runs in windows(buf):
        try:
            _, cmd, _ = decode(runs)
        except ValueError as e:
            reasons[str(e)] = reasons.get(str(e), 0) + 1
        else:
            picks.setdefault(bool(cmd), dict(start=start, runs=runs))
            if len(picks) == 2:
                break
    if picks:
        return dict(row, picks=list(picks.values()))
    return dict(row, miss=reasons or 'no full START/STOP')


def corpus(root):
    for family in FAMILIES:
        for path in sorted((root/'i2c'/family).glob('*.sr')):
            yield dict(file=path.relative_to(root).as_posix(),
                       sha256=sha256(path.read_bytes()).hexdigest(), **first(path))


if __name__ == '__main__':
    print(json.dumps(list(corpus(Path(sys.argv[1]))), separators=(',', ':')))
