"""USB low-speed host and independent wire observer. No assembler, firmware or receipts."""
from dataclasses import dataclass, replace
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'usb_ep0'))
from wire import BIT, J, K, SE0, ACK, IN, OUT, SETUP, DATA0, DATA1, Packet, encode, decode, need

DEVICE = bytes.fromhex('12 01 00 02 00 00 00 08 FF 12 78 56 00 01 00 00 00 01')
CONFIG = bytes.fromhex('09 02 19 00 01 01 00 80 19 09 04 00 00 01 FF 00 00 00 07 05 81 03 01 00 0A')
REPORTS = (b'\x2a', b'\x35')
TURN = 4*BIT  # first K relative to the SE0 -> J edge


def plan(address):
    """Host script. Reserve IN by cell count only. Never inject device data."""
    need(0 < address < 128, 'address range')
    rows = []

    def send(name, pid, target, *, ep=0, data=b'', cells=0, hurt='', why=''):
        token = encode(pid, target | ep << 7, 'crc' if hurt == 'token' else '')
        if pid == IN:
            follow = encode(ACK, damage=hurt) if cells else b''
        else:
            toggle = DATA1 if (pid == OUT) != (hurt == 'toggle') else DATA0
            follow = encode(toggle, data, hurt)
        rows.append(dict(name=name, token=token.hex(), follow=follow.hex(), cells=cells, why=why))

    def read(label, target, kind, length, sizes):
        send(label, SETUP, target, data=bytes((128, 6, 0, kind, 0, 0, length, 0)))
        if label == 'probe':
            send('early-probe', OUT, target, why='stage')
        for i, n in enumerate(sizes):
            if label == 'device' and i == 1:
                send('early-out', OUT, target, why='stage')
                send('bad-token', IN, target, hurt='token', why='CRC5')
            # Host got the final header byte, but its ACK never reached the device.
            loss = 'absent' if label == 'header' and i == 1 else ''
            send(f'{label}+{8*i}', IN, target, cells=n, hurt=loss, why=loss)
        if label == 'device':
            send('wrong-toggle', OUT, target, hurt='toggle', why='toggle')
        send(label+'-end', OUT, target)

    read('probe', 0, 1, 8, [99])
    assign = bytes((0, 5, address, 0, 0, 0, 0, 0))
    send('bad-request', SETUP, 0, data=assign, hurt='crc', why='CRC16')
    send('set-address', SETUP, 0, data=assign)
    send('address-lost', IN, 0, cells=35, hurt='absent', why='absent')
    send('early-address', IN, address, why='address')
    send('address-corrupt', IN, 0, cells=35, hurt='pid', why='PID')
    send('address-commit', IN, 0, cells=35)
    send('old-address', SETUP, 0, data=bytes.fromhex('80 06 00 01 00 00 12 00'), why='address')
    read('device', address, 1, 18, [99, 100, 52])
    read('header', address, 2, 9, [99, 43])
    read('configuration', address, 2, 25, [99, 100, 99, 43])
    send('unconfigured', IN, address, ep=1, why='disabled')
    send('set-config', SETUP, address, data=bytes.fromhex('00 09 01 00 00 00 00 00'))
    send('config-lost', IN, address, cells=35, hurt='absent', why='absent')
    send('live-report', IN, address, ep=1, cells=43)
    send('config-retry', IN, address, cells=35)
    send('elsewhere', IN, (address+4) % 120 or 120, ep=1, why='address')
    send('wrong-endpoint', IN, address, ep=2, why='endpoint')
    send('report-lost', IN, address, ep=1, cells=43, hurt='absent', why='absent')
    send('report-corrupt', IN, address, ep=1, cells=43, hurt='pid', why='PID')
    for i in range(3):
        send(f'report-{i}', IN, address, ep=1, cells=43)
    # The next valid SETUP must supersede this one before any data is sent.
    by = {r['name']: r for r in rows}
    rows.insert(rows.index(by['device']), dict(by['header'], name='aborted-header'))
    chunk = by['device+8' if address & 1 else 'configuration+8']
    rows.insert(rows.index(chunk), dict(chunk, name='chunk-lost', follow='', why='absent'))
    report = by['report-1']
    k = rows.index(report)
    rows[k:k] = [
        dict(report, name='short-ack', follow=encode(ACK, damage='eop').hex(), why='EOP'),
        # One live address bit at a time, each with a fresh, correct CRC5.
        *(dict(by['elsewhere'], name=f'alias-{k}',
               token=encode(IN, 128 | (address ^ (1 << k))).hex()) for k in range(7)),
    ]
    return rows


def paint(rows, starts, size):
    """Absolute SOPs in clocks. J=1 on the isolated receive pair during TX."""
    need(len(rows) == len(starts), 'poll count')
    rx, windows, pos = bytearray([J])*size, [], 0
    for i, (r, a) in enumerate(zip(rows, starts)):
        token, follow = bytes.fromhex(r['token']), bytes.fromhex(r['follow'])
        z = a+BIT*len(token)
        d = z+3*BIT+(i*7 % 18)
        if r['cells']:
            d += TURN-BIT+r['cells']*BIT
        e = d+BIT*len(follow)
        need(pos <= a and e <= size, 'packet overlap', r['name'])
        for at, packet in ((a, token), (d, follow)):
            for v in packet:
                rx[at:at+BIT] = bytes([v])*BIT
                at += BIT
        windows.append(dict(name=r['name'], token=[a, z], follow=[d, e], why=r['why']))
        pos = e
    return rx, windows


@dataclass(frozen=True)
class State:
    address: int = 0
    configured: bool = False
    toggle: int = 0
    stage: str = 'idle'
    value: int = 0
    offset: int = 0


@dataclass(frozen=True)
class Job:
    name: str
    before: State
    after: State
    why: str
    reply: Packet
    start: int
    end: int


def setup(s, data):
    need(len(data) == 8, 'setup length')
    req, op, val, kind, i, j, count, high = data
    need(i == j == high == 0, 'request')
    if (req, op) == (128, 6):
        need(val == 0 and (kind, count) in ((1, 8), (1, 18), (2, 9), (2, 25)), 'descriptor')
        return replace(s, stage='device' if kind == 1 else 'config', value=count, offset=0)
    need(req == kind == count == 0, 'request')
    if op == 5:
        need(not s.address and 0 < val < 128, 'set address')
        return replace(s, stage='assign', value=val)
    need(op == 9 and s.address and val == 1, 'set configuration')
    return State(s.address, configured=True, stage='enable', value=val)


def read_in(s, ep):
    """Reply and candidate successor. Only a decoded ACK installs the successor."""
    if ep == 1:
        need(s.configured, 'disabled')
        return Packet((DATA0, DATA1)[s.toggle], REPORTS[s.toggle]), replace(s, toggle=s.toggle ^ 1)
    need(ep == 0, 'endpoint')
    if s.stage == 'assign':
        return Packet(DATA1), State(s.value)
    if s.stage == 'enable':
        # EP0 status replay cannot reset a live interrupt endpoint.
        return Packet(DATA1), replace(s, stage='idle', value=0)
    need(s.stage in ('device', 'config'), 'stage')
    desc = DEVICE if s.stage == 'device' else CONFIG
    data = desc[s.offset:min(s.offset+8, s.value)]
    # These particular fixed chunks have one stuffed cell each.
    stuff = int((s.stage == 'device' and s.offset in (8, 16)) or
                (s.stage == 'config' and s.value == 25 and s.offset == 8))
    reply = Packet(DATA0 if s.offset & 8 else DATA1, data, stuff=stuff)
    k = s.offset+len(data)
    return reply, replace(s, offset=k, stage='status' if k == s.value else s.stage)


def inspect(rx, windows):
    """Decode both host packets and infer transfer state solely from the received pair."""
    jobs, state, pos = [], State(), 0
    final_sent = False
    for w in windows:
        a, z = w['token']
        d, e = w['follow']
        name = w['name']
        need(pos <= a < z < d <= e <= len(rx), 'window', name)
        need(rx[pos:a] == b'\1'*(a-pos) and rx[z:d] == b'\1'*(d-z), 'host collision', name)
        before, why, reply, start, end = state, '', None, None, None
        try:
            token = decode(rx[a:z])
            need(token.pid in (SETUP, OUT, IN), 'token')
            if token.pid == IN:
                need(token.address == state.address, 'address')
                reply, successor = read_in(state, token.ep)
                start = z-BIT+TURN
                end = start+BIT*(35+8*len(reply.data)+reply.stuff)
                need(3*BIT <= d-end < 3*BIT+18, 'host ACK timing')
                # A later valid OUT status can confirm a final IN despite a lost ACK.
                final_sent = successor.stage == 'status'
                need(decode(rx[d:e]).pid == ACK, 'handshake')
                state = successor
            else:
                need(token.ep == 0, 'endpoint')
                need(3*BIT <= d-z < 3*BIT+18, 'host DATA timing')
                data = decode(rx[d:e])
                if token.pid == SETUP:
                    need(data.pid == DATA0, 'toggle')
                    successor = setup(state, data.data)
                else:
                    need(state.stage == 'status' or final_sent, 'stage')
                    need(data.pid == DATA1, 'toggle')
                    need(not data.data, 'status length')
                    successor = replace(state, stage='idle', value=0, offset=0)
                need(token.address == state.address, 'address')
                state = successor
                final_sent = False
                reply, start = Packet(ACK), e-BIT+TURN
                end = start+19*BIT
        except ValueError as exc:
            why = str(exc)
            need(state == before, 'state mutation', name)
        need(why == w['why'], 'diagnosis', name, why, w['why'])
        if reply:
            need(rx[start:end] == b'\1'*(end-start), 'host during drive', name)
        jobs.append(Job(name, before, state, why, reply, start, end))
        pos = e
    need(rx[pos:] == b'\1'*(len(rx)-pos), 'host tail')
    return jobs


def pack(word):
    """Resolve the two D− sinks, SE0 request and active-low UO6 enable from a pins.sv word."""
    oe = word >> 8 & 255
    need(not (oe & ~0xA4), 'foreign enable')
    sinks = oe & 0x24
    need(sinks != 0x24 and not word & 255, 'conflicting sinks')
    return int(not sinks) | (oe & 128) >> 6 | (0 if word & (1 << 22) else 4)


def check(tx, jobs, control=False):
    """Observe all ticks of DM (bit 0), SE0 (bit 1) and enable (bit 2). Idle is 1."""
    pos, delivered, reports, assembled = 0, [], [], b''
    for j in jobs:
        if not j.reply:
            continue
        need(pos <= j.start and tx[pos:j.start] == b'\1'*(j.start-pos), 'extra drive', j.name)
        raw = tx[j.start:j.end]
        need(len(raw) == j.end-j.start and all(4 <= v <= 7 for v in raw), 'drive gap', j.name)
        need(6 not in raw, 'DM during SE0', j.name)
        packet = decode(bytes(SE0 if v & 2 else J if v & 1 else K for v in raw))
        need(packet == j.reply, 'wrong packet', j.name, packet.display(), j.reply.display())
        pos = j.end
        if j.before.stage in ('device', 'config') and packet.pid in (DATA0, DATA1):
            # Retransmissions replace the same slot. Count delivery only on OUT status.
            assembled = assembled[:j.before.offset] + packet.data
        elif j.before.stage in ('device', 'config', 'status') and j.after.stage == 'idle' and packet.pid == ACK:
            delivered.append(assembled)
        elif j.before.configured and packet.data and not j.why:
            reports.append(packet.data)
    need(tx[pos:] == b'\1'*(len(tx)-pos), 'extra tail')
    need(delivered == ([] if control else [DEVICE[:8], DEVICE, CONFIG[:9], CONFIG]), 'descriptors')
    need(reports == list(REPORTS)*(1 if control else 2), 'reports')
    return delivered, reports


def mutations(tx, jobs, windows):
    """Replay altered output traces. Each must fail for the expected reason."""
    outcomes = []
    by = {j.name: j for j in jobs}
    win = {w['name']: w for w in windows}

    def alter(reason, at, data):
        bad = bytearray(tx)
        bad[at:at+len(data)] = data
        try:
            check(bad, jobs)
        except ValueError as exc:
            need(exc.args[0] == reason, 'wrong rejection', reason, exc)
            outcomes.append(reason)
        else:
            raise ValueError('escaped', reason)

    ack, first, second = by['probe'], by['report-0'], by['report-1']
    alter('extra drive', win['old-address']['follow'][1]-BIT+TURN, tx[ack.start:ack.end])
    alter('extra drive', win['unconfigured']['token'][1]-BIT+TURN, tx[first.start:first.end])
    for name in ('early-probe', 'early-out'):
        alter('extra drive', win[name]['follow'][1]-BIT+TURN, tx[ack.start:ack.end])
    for name in ('header-end', 'live-report', 'config-retry'):
        j = by[name]
        alter('drive gap', j.start, b'\1'*(j.end-j.start))
    # Replaying EP0 status must not restart EP1 at DATA0.
    alter('wrong packet', by['report-lost'].start, tx[second.start:second.end])
    # Advance after lost ACK, then separately flip only a PID with a valid CRC.
    alter('wrong packet', by['report-corrupt'].start, tx[second.start:second.end])
    wrong = encode(DATA1, REPORTS[0])
    alter('wrong packet', second.start, b''.join(bytes([{J: 5, K: 4, SE0: 7}[v]])*BIT for v in wrong))
    i = by['device+8'].start+20*BIT
    alter('stuff', i, bytes([tx[i-1]])*BIT)
    i = by['device+0'].start+25*BIT
    alter('CRC16', i, bytes([tx[i] ^ 1])*BIT)
    alter('cadence', i+1, bytes([tx[i] ^ 1]))
    alter('DM during SE0', first.end-2*BIT, b'\6')
    alter('drive gap', first.end-1, b'\1')
    return outcomes


def drivers(oe, jobs):
    """Two sinks share D−. The resolved wire alone cannot identify a wrong driver."""
    for j in jobs:
        if not j.reply:
            continue
        s = j.before
        f = (s.configured and bool(j.reply.data)) or (s.stage == 'config' and (s.value, s.offset) != (9, 8))
        sink = 0x20 if f and j.reply.pid != ACK else 4
        need(oe[j.start] == sink and set(oe[j.start:j.end]) <= {0, 128, sink},
             'sink', j.name)
