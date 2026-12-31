"""10 Mb/s serial PHY-side peer, independent frame checks and Atlas pin schedule."""
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import json
import re
import struct
import sys
import zlib

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from fixture import Bench, host, join, receive
from program import lanes
from timing import drive, recover, EXTRA, APPROVED

T = 9
LEAD = b'\x55'*7 + b'\xd5'
BROADCAST = b'\xff'*6
LOCAL = bytes.fromhex('020000000001')
TARGET = bytes([192, 0, 2, 1])
FORMAT = '!6s6sHHHBBH6s4s6s4s18s'
# One cold boot. Every PUSH is a zero. The external sender alone varies.
TRIALS = [
    ('valid', 2), ('fcs-bit0', 2), ('valid', 37), ('fcs-bit31', 37),
    ('fcs-bit11', 37), ('fcs-bit19', 37), ('changed-id', 37),
    ('runt', 37), ('extra', 37), ('off-target', 37),
    ('sender-mismatch', 37), ('bad-sfd', 37), ('valid', 170),
    ('bad-preamble', 170), ('bad-pad', 170), ('reserved', 255),
    ('valid', 254),
] + EXTRA


def require(ok, *message):
    if not ok:
        raise ValueError(*message)


def packet(kind, peer):
    """Independent requester. No frame data is sent through the Atlas host."""
    mac = bytes([2, 0, 0, 0, 0, peer])
    ip = bytes([192, 0, 2, peer])
    dst = bytes([192, 0, 2, 99]) if kind == 'off-target' else TARGET
    sha = mac if kind != 'sender-mismatch' else mac[:-1]+b'\x23'
    body = struct.pack(FORMAT, BROADCAST, mac, 0x806, 1, 0x800, 6, 4, 1, sha, ip,
                       bytes(6), dst, bytes(18))
    frame = bytearray(LEAD + body + struct.pack('<I', zlib.crc32(body)))
    if kind == 'dither-bad-fcs':
        frame[69] ^= 8
    elif kind.startswith('fcs-bit'):
        bit = int(kind[7:])
        frame[68+bit//8] ^= 1 << (bit % 8)
    elif kind == 'changed-id':
        for k in (19, 35, 39):
            frame[k] ^= 1
    elif kind == 'runt':
        # Preserve every data bit under the expected sampling window. The
        # PHY's validity envelope alone indicates the missing last octet.
        del frame[-1:]
    elif kind == 'extra':
        frame.append(0)
    elif kind == 'bad-sfd':
        frame[7] ^= 128
    elif kind == 'bad-preamble':
        frame[2] ^= 16
    elif kind == 'bad-pad':
        frame[56] ^= 4
    return bytes(frame)


def generate():
    src, (image, _) = join(lanes())
    require(image[:6] == bytes.fromhex('6ad888881100'), 'header')
    b = Bench(90)
    b.boot(image)
    for src_lane, dst_lane in ('BC', 'CD', 'DA'):
        b.cmd(host.route(dst_lane, src_lane))
    intervals = []
    for j, (kind, peer) in enumerate(TRIALS):
        for _ in range(8):
            b.cmd(host.transaction('B', tx=0), snapshot=0x800)
        start = b.tick(11600) + (23 + (j*47) % 181)
        intervals.append((start, kind, peer))
        for k in range(8):
            value = peer if kind in APPROVED and k == 7 else 0
            b.cmd(host.transaction('A', pop=True), byte=value)
    b.tick(16, enable=False, rst_n=False)
    b.overlay(0, len(b), ui_mask=0x20, pad_mask=0x10)
    for start, kind, peer in intervals:
        wire = packet(kind, peer)
        bits = packet('valid', peer) if kind == 'runt' else wire
        b.overlay(start, len(wire)*8*T, pad_mask=0x10, outside=0x10)
        drive(b, start, bits, kind)
    return src, image, b


def make(folder):
    src, image, b = generate()
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(src)
    (folder/'image.bin').write_bytes(image)
    print(len(b), 'ticks', len(TRIALS), 'requests', 'image', sha256(image).hexdigest())


def cell_bytes(bits):
    require(len(bits) % (8*T) == 0, 'non-octet envelope')
    data = bytearray(len(bits)//(8*T))
    for k in range(0, len(bits), T):
        require(bits[k:k+T] == bytes([bits[k]])*T, 'off-cell transition', k)
        data[k//(8*T)] |= bits[k] << ((k//T) % 8)
    return bytes(data)


def validate(frame, reply=False):
    """Independent semantic parser on actual RX_DV or TX_EN delimited octets."""
    if len(frame) != 72 or frame[:8] != LEAD:
        return 0
    if zlib.crc32(frame[8:-4]) != int.from_bytes(frame[-4:], 'little'):
        return 0
    da, sa, et, hw, proto, hlen, plen, op, sha, spa, tha, tpa, pad = struct.unpack(FORMAT, frame[8:-4])
    if (et, hw, proto, hlen, plen, op) != (0x806, 1, 0x800, 6, 4, 1+int(reply)):
        return 0
    if sa != sha or pad != bytes(18):
        return 0
    if reply:
        if sa != LOCAL or spa != TARGET or da != tha:
            return 0
        peer_mac, peer_ip = da, tpa
    else:
        if da != BROADCAST or tha != bytes(6) or tpa != TARGET:
            return 0
        peer_mac, peer_ip = sa, spa
    if peer_ip[:3] != TARGET[:3] or peer_mac != LOCAL[:5]+peer_ip[3:]:
        return 0
    return peer_ip[-1] if 2 <= peer_ip[-1] <= 254 else 0


def spans(flag):
    return [m.span() for m in re.finditer(b'\x01+', flag)]


def decode(stim, pins):
    dv = bytes(v >> 4 & 1 for v in stim)
    rxd = bytes(v >> 13 & 1 for v in stim)
    arrivals = spans(dv)
    require(len(arrivals) == len(TRIALS), 'RX count')
    require(len(pins) == len(stim), 'trace count')
    enable = bytes(v >> 1 & 1 for v in pins)
    txd = bytes(v & 1 for v in pins)
    require(all(x != 1 for x in pins), 'TXD not parked')
    tx = spans(enable)
    rows = []
    ix = 0
    for j, ((a, b), (kind, peer)) in enumerate(zip(arrivals, TRIALS)):
        request, sampled, shifted = recover(rxd[a:b], kind)
        require(request == packet(kind, peer), 'stimulus payload', j)
        on_grid = validate(request)
        require(on_grid == (peer if kind in APPROVED or kind == 'early-4' else 0), 'center intent', j)
        if kind == 'early-4':
            # The early preamble edge changes only the final bit of octet 2
            # at receiver phase. Neither FCS nor any covered bit changed.
            require(sampled == request[:2] + b'\xd5' + request[3:], 'phase witness')
            require(zlib.crc32(sampled[8:-4]) == int.from_bytes(sampled[-4:], 'little'), 'FCS drift')
        else:
            require(sampled == request, 'unexpected phase error', j)
        accepted = validate(sampled)
        require(accepted == (peer if kind in APPROVED else 0), 'receiver intent', j)
        end = arrivals[j+1][0] if j+1 < len(arrivals) else len(stim)
        reply, c, gap = b'', None, None
        if accepted:
            require(ix < len(tx), 'missing reply', j)
            c, d = tx[ix]
            ix += 1
            gap = c-b
            require(gap >= 96*T and end-d >= 96*T, 'IFG', j, gap)
            require(gap == 905+16*bin(peer).count('1'), 'turnaround', j, gap)
            reply = cell_bytes(txd[c:d])
            require(validate(reply, True) == accepted, 'ARP reply or FCS', j, reply.hex())
        require(ix == len(tx) or tx[ix][0] >= end, 'unsolicited reply', j)
        rows.append((j, kind, peer, a, b-a, c, gap, reply[-4:].hex(), shifted, on_grid, accepted))
    require(ix == len(tx), 'unsolicited TX')
    return rows


def check(folder, trace):
    src, image, b = generate()
    require((folder/'boot.asm').read_text() == src and (folder/'image.bin').read_bytes() == image, 'image')
    require(json.loads((folder/'calls.json').read_bytes()) == dict(calls=b.calls, clocks=len(b)), 'calls')
    with (folder/'stim.txt').open() as f:
        for v, run in groupby(b.stim):
            require(f.readline() == f'{sum(1 for _ in run)} {v:05x}\n', 'stimulus')
        require(not f.read(), 'trailing stimulus')
    require(trace.stat().st_size == 7*len(b), 'trace size')
    pins = bytearray()
    for i, raw in enumerate(trace.read_bytes().splitlines()):
        require(re.fullmatch(rb'[0-9A-Fa-f]{6}', raw), 'hex', i)
        v = int(raw, 16)
        require(v & 0xf2ffff == 0xf20000, 'unassigned output changed', i)
        pins.append((v >> 18) & 3)
    rows = decode(b.stim, pins)
    answers = receive(folder, trace)
    require(all(ans['accepted'] for ans in answers), 'host command rejected')
    bad = bytearray(pins)
    pos = rows[0][5] + 71*8*T
    for i in range(pos, pos+T):
        bad[i] ^= 1
    try:
        decode(b.stim, bad)
    except ValueError as exc:
        require(exc.args[:2] == ('ARP reply or FCS', 0), 'mutation reason', exc)
    else:
        raise ValueError('mutated reply accepted')
    print('index,kind,peer,rx_start,rx_ticks,tx_start,gap_ticks,reply_fcs_wire,shifted_edges,center_id,phase5_id')
    for row in rows:
        print(*row, sep=',')
    print('PASS', len(b), 'ticks,', len(rows), 'requests,', len(spans(bytes(v>>1 for v in pins))),
          'replies, reply mutation rejected')


if __name__ == '__main__':
    if len(sys.argv) >= 2 and sys.argv[1] in ('make-nominal', 'check-nominal'):
        TRIALS = TRIALS[:-len(EXTRA)]
        sys.argv[1] = sys.argv[1].split('-')[0]
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
