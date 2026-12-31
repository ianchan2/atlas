"""Decode measured Manchester edges and TX cells without executing the firmware."""
import re
import zlib

from wire import TRIALS, boundary, request


def require(ok, *reason):
    if not ok:
        raise ValueError(*reason)


def spans(bits):
    return [m.span() for m in re.finditer(b'\x01+', bits)]


def octets(bits):
    require(len(bits) % 8 == 0, 'partial octet')
    return bytes(sum(bit << i for i, bit in enumerate(bits[k:k+8]))
                 for k in range(0, len(bits), 8))


def manchester(line):
    # Start on the first cell boundary. Two short runs after a midpoint
    # indicate a boundary then a midpoint. A long run goes straight across.
    marks = []
    previous = 0
    at_boundary = True
    for t in range(1, len(line)):
        if line[t] == line[t-1]:
            continue
        gap = t-previous
        if gap in (4, 5):
            if at_boundary:
                marks.append(t)
            at_boundary = not at_boundary
        else:
            require(not at_boundary and gap in (8, 9, 10), 'Manchester interval', len(marks), gap)
            marks.append(t)
        previous = t
    require(not at_boundary and len(line)-previous in (4, 5), 'Manchester end')
    return octets([line[t] for t in marks]), marks


def semantic(packet, reply=False):
    # Parse by wire offsets, separately from the peer's struct layout.
    if len(packet) != 72 or packet[:8] != b'\x55'*7+b'\xd5':
        return 0
    if zlib.crc32(packet[8:-4]) != int.from_bytes(packet[-4:], 'little'):
        return 0
    if packet[20:29] != bytes.fromhex('080600010800060400') or packet[29] != 1+int(reply):
        return 0
    da, sa = packet[8:14], packet[14:20]
    sha, spa, tha, tpa = packet[30:36], packet[36:40], packet[40:46], packet[46:50]
    if sa != sha or packet[50:68] != bytes(18):
        return 0
    local = bytes.fromhex('020000000001')
    target = bytes.fromhex('c0000201')
    if reply:
        if da != tha or sa != local or spa != target:
            return 0
        mac, ip = da, tpa
    else:
        if da != b'\xff'*6 or tha != bytes(6) or tpa != target:
            return 0
        mac, ip = sa, spa
    if ip[:3] != target[:3] or mac != local[:5]+ip[3:]:
        return 0
    return ip[3] if 2 <= ip[3] <= 254 else 0


def fixed_errors(line, marks):
    # Give the open-loop sampler all nine phases and both polarities.
    # Ignore cells outside the shared span of the two clocks.
    n = min(len(marks), len(line)//9)
    data = bytes(line[t] for t in marks[:n])
    misses = [sum(a != b for a, b in zip(data, line[k::9])) for k in range(9)]
    return min(min(misses), n-max(misses))


def inspect_rx(line, trial, pulses, tail):
    kind, station, ppm, phase = trial
    if kind == 'missing-edge':
        try:
            manchester(line)
        except ValueError as exc:
            require(exc.args[:2] == ('Manchester interval', 12), 'wrong line fault', exc)
        else:
            raise ValueError('missing midpoint decoded')
        # Before the damaged cell the preamble has five visible falling
        # midpoints. One more falling edge is reported before B abandons it.
        falling = [t+3 for t in range(1, 16*9) if line[t-1] and not line[t]]
        require(len(falling) == 8 and pulses == [falling[k] for k in (0, 1, 2, 4, 5, 7)],
                'loss of sync')
        return 0, None, None, None, None, None

    packet, marks = manchester(line)
    expected = request(kind, station)
    if kind == 'short-dv':
        expected = expected[:-1]
    require(packet == expected, 'RX octets', kind, station)
    if len(packet) == 72:
        difference = zlib.crc32(packet[8:68]) ^ int.from_bytes(packet[68:], 'little')
        if kind.startswith('fcs'):
            require(difference == 1 << int(kind[3:]), 'fault bit', kind)
        elif kind == 'stale':
            require(difference and all(packet[i] == station ^ 1 for i in (19, 35, 39)),
                    'stale FCS control')
        else:
            require(not difference, 'expected intact FCS', kind)
    verdict = semantic(packet)
    require(verdict == (station if kind == 'good' else 0), 'RX semantics', kind)
    drift = [t - (9*i+4) for i, t in enumerate(marks)]
    jittered = sum(t != boundary(2*i+1, ppm, phase, False) for i, t in enumerate(marks))
    if ppm:
        require(jittered > 80, 'jitter coverage', kind)
    if verdict and isinstance(ppm, tuple):
        require(len(line) == 5184 and drift[287]*ppm[0] >= 250000, 'intra-frame reversal')
    elif verdict:
        require(abs((len(line)-5184)*1000000 - 5184*ppm) < 1000000, 'frame drift')
    errors = fixed_errors(line, marks) if verdict else None
    if verdict and (isinstance(ppm, tuple) or abs(ppm) >= 2500):
        require(errors >= 180 and max(map(abs, drift)) >= 12, 'weak drift witness')
    elif verdict:
        require(errors == 0, 'missing near-nominal control')
    # On an incorrect constant, B stops after that octet. For the short
    # carrier only, the last data octet is still present outside the envelope.
    count = {'other-ip': 400, 'sfd': 64}.get(kind, 576)
    if kind == 'short-dv':
        line += tail
        full, marks = manchester(line)
        require(semantic(full) == station, 'short DV must preserve the valid data')
    visible = [t+3 for i, t in enumerate(marks[:count]) if i % 8 != 7 and not line[t]]
    require(pulses == visible, 'recovery strobes', kind, station)
    return verdict, min(drift), max(drift), jittered, marks[-1], errors


def decode(b, windows, pins):
    require(len(b) == len(pins), 'pin count')
    require(all(v & 3 != 1 for v in pins), 'TXD not parked')
    f = spans(bytes(v >> 3 for v in pins))
    begin, stop = (next(c['close'] for c in b.calls if c.get('frame', {}).get('lane') == 5
                        and c['frame']['ext'] and c['frame']['payload'] == op) for op in (7, 8))
    require(f == [(t+4, t+21) for t in range(begin+257, stop, 257)], 'F cadence')
    arrivals = spans(bytes(v >> 4 & 1 for v in b.stim))
    require(len(arrivals) == len(TRIALS) == len(windows), 'request count')
    rows = []
    cursor = 0
    for j, ((start, end), (a, z), trial) in enumerate(zip(windows, arrivals, TRIALS)):
        name, peer, _, _ = trial
        require(start <= a < z <= end, 'RX window', j)
        require(not any(v & 7 for v in pins[cursor:start]), 'output outside trial', j)
        require(all((v >> 8 & 7) == 4 for v in b.stim[start:end]), 'host active', j)
        cursor = end
        pulses = [t-a for t in range(start, end) if pins[t] & 4]
        line = bytes(v >> 13 & 1 for v in b.stim[a:z])
        tail = bytes(v >> 13 & 1 for v in b.stim[z:z+72]) if name == 'short-dv' else b''
        verdict, lo, hi, moved, last, errors = inspect_rx(line, trial, pulses, tail)
        sent = spans(bytes(v >> 1 & 1 for v in pins[start:end]))
        require(len(sent) == int(bool(verdict)), 'TX count', j)
        tx = gap = fcs = None
        if verdict:
            tx, finish = (start+k for k in sent[0])
            gap = tx-z
            require(finish-tx == 5184 and 96*9 <= gap <= 1450, 'TX window', j)
            require(j+1 == len(arrivals) or arrivals[j+1][0]-finish >= 96*9, 'next gap', j)
            data = bytes(v & 1 for v in pins[tx:finish])
            require(all(data[s:s+9] == data[s:s+1]*9 for s in range(0, len(data), 9)),
                    'off-grid TX', j)
            reply = octets(data[::9])
            require(semantic(reply, True) == verdict, 'reply or FCS', j)
            fcs = reply[-4:].hex()
            payload = bytes([peer])*3 + request('good', peer)[-4:]
            # One extra pair of ticks per set bit in E's input and
            # per peer bit in each of eight C/D coefficient blocks.
            weight = sum(8-bin(byte).count('1') for byte in payload)
            require(tx-a-last == 1185+16*bin(peer).count('1')+2*weight, 'turnaround', j)
        rows.append((j, name, peer, a, z-a, lo, hi, moved, len(pulses), tx, gap, fcs, errors, verdict))
    require(not any(v & 7 for v in pins[cursor:]), 'late output')
    return rows, len(f)
