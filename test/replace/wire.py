"""Standalone 6AD8 replacement vectors for tests/pins.sv. No RTL, SDK or simulator imports."""
from binascii import crc_hqx
import argparse
from array import array
from hashlib import sha256
import json
from pathlib import Path
import re

A, B, C, D, E, F = range(6)
NAMES = 'ABCDEF'
SERIAL = 0x010000
PARK = 0xf20000
DWIDTH = 60 * 4 * 205
WORDS = 256


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def frame(lane, rw=0, ext=0, op=0, value=0):
    # MSB first. The even parity bit occupies bit 9 and includes the stop bit.
    v = lane << 15 | rw << 13 | ext << 12 | op << 10 | value << 1 | 1
    v |= (bin(v).count('1') & 1) << 9
    return format(v, '018b')


def bits(words):
    return ''.join(format(w, '016b') for w in words)


def invert(s):
    return s.translate(str.maketrans('01', '10'))


def change(s, at):
    return s[:at] + invert(s[at]) + s[at+1:]


def program(i, version):
    # Fill unused rows distinctly, then branch to a tail that actually issues row 255.
    words = [(0x5bd1 * pc + i * 127 + version * 19) & 65535 for pc in range(WORDS)]
    if version == 0:
        # D writes its dedicated output and open-drain UIO2, each with 205-clock holds.
        if i == D:
            words[:240] = [0x10cc, 0x16cc, 0x11cc, 0x17cc] * 60
        words[240 if i == D else 0] = 0xb1fd
        words[253:] = [0xc130 + i, 0xc013, 0]
    elif version == 1:
        words[0] = 0xb1fc
        words[252:] = [0xc015, 0xc2b0 + i, 0xc013, 0]
    elif version == 2:
        words[0] = 0xc5ff   # deliberate fault 4
    else:
        raise ValueError(version)
    return bits(words)


def period(mode, index):
    if mode == 'jitter':
        if index in (17, 4113, 8209):
            return 63
        return (4, 5, 7, 4, 6, 5, 4)[index % 7]
    if mode == 'timeout' and index == 107:
        return 65
    if mode == 'late_close' and index == 8225:
        return 65
    return 4


class Suite:
    def __init__(self, mhz):
        self.speed = int(mhz == 90) << 18
        self.stim = bytearray()
        self.t = self.phase = 0
        self.calls = []
        self.traces = []
        self.mhz = mhz

    def emit(self, clocks, low3=4, active=True):
        require(clocks > 0, ('bad run', clocks))
        # Outside pins pulled high. UI[7:3] high keeps the listener quiescent.
        v = self.speed | (0x30000 if active else 0) | 0xf8ff | (low3 << 8)
        self.stim.extend(f'{clocks} {v:05x}\n'.encode())
        self.t += clocks

    def reset(self):
        self.emit(9, active=False)
        self.emit(10)
        self.phase = 0

    def window(self, label, seq, ack, *, live=True, mutate=True, value=None,
               verify='', expected='', mode='fast', dirty=False, interrupted=False):
        self.emit(5, 0)
        rec = dict(label=label, first=self.t, length=len(seq), mode=mode, ack=ack,
                   phase=self.phase if live else None, value=value,
                   wire_sha256=digest(seq.encode()), dirty=dirty)
        if verify:
            rec['echo'] = verify
            rec['intended'] = expected or verify
            rec['echo_start'] = 4114 if live else 24624
        for k, bit in enumerate(seq):
            dt = period(mode, k)
            high = 3 if mode == 'jitter' and dt > 4 else 2
            if dirty and k == len(seq)-1:
                high = dt
            self.emit(high, 1 | (int(bit) << 1))
            if high < dt:
                self.emit(dt-high, int(bit) << 1)
        rec['close'] = self.t
        self.calls.append(rec)
        if interrupted:
            self.reset()
        else:
            self.emit(7)
            if live and ack and mutate:
                self.phase ^= 1
        return rec['close'] + 3

    def cold(self, legacy=False, bad=False):
        self.reset()
        image = bits([0x6ad7 if legacy else 0x6ad8, 0x1111, 0x1100])
        image += ''.join(program(i, 0) for i in range(6))
        tag = 0x5ad0 ^ crc_hqx(int(image,2).to_bytes(3078,'big'),0xffff)
        wire = change(image, 24623) if bad else image
        self.window('legacy profile' if legacy else 'bad cold pair' if bad else 'boot',
                    wire + invert(wire) + bits([tag]), int(not legacy and not bad),
                    live=False, verify='' if legacy else wire, expected=image)

    def ctl(self, i, op, value, ack=1):
        return self.window(f'control {i}/{op}/{value:02x}', frame(i, 0, 1, op, value), ack)

    def diag(self, i, flags):
        self.ctl(7, 3, 0xd0+i)
        self.window('diagnostic '+NAMES[i], frame(C), 1, mutate=False, value=flags|i)

    def push(self, i):
        self.window('push '+NAMES[i], frame(i, 2, value=0x5a), 1, value=0x800)

    def pop(self, i, result):
        self.window('pop '+NAMES[i], frame(i, 1), 1, value=result)

    def trial(self, i, new):
        self.push(i)
        self.emit(20)
        self.pop(i, 0x800)  # paused proof, no token may have executed
        self.ctl(i, 2, 2)
        self.emit(20)
        self.pop(i, 0xc00 | ((0x5a ^ (0xb0+i) if new else 0x30+i) << 1))

    def update(self, i, case, accept=False, *, eligible=True, version=1, mode='fast'):
        marker = frame(7, 0, 1, 2, 0xa0+i)
        intended = program(i, version)
        data = intended
        checks = invert(intended)
        tag = bits([(0x5ab0+i) ^ crc_hqx(int(intended,2).to_bytes(512,'big'),0xffff)])
        if case == 'wrong tag':
            tag = change(tag, 15)
        if case == 'parity':
            marker = change(marker, 8)
        if case == 'last complement':
            checks = change(checks, 4095)
        if case == 'last write':
            data = change(data, 4095)
        if case in ('paired corruption','recomputed'):
            data = change(data, 253*16+15)
            checks = invert(data)
            if case == 'recomputed':
                tag = bits([(0x5ab0+i) ^ crc_hqx(int(data,2).to_bytes(512,'big'),0xffff)])
        seq = marker + data + checks + tag
        require(len(seq) == 8226, len(seq))
        if case == 'extra':
            seq += '0'
        if case in ('marker', 'partial', 'reset'):
            seq = seq[:{'marker':18, 'partial':18+113*16+7, 'reset':18+127*16+3}[case]]
        echo = eligible and len(seq) >= 8226 and mode != 'timeout'
        return self.window('replace '+NAMES[i]+' '+case, seq, None if case=='reset' else int(accept),
                           verify=data if echo else '', expected=intended,
                           dirty=case=='dirty', mode=mode, interrupted=case=='reset')

    def reference(self, case):
        self.push(D)
        issue = self.ctl(D, 2, 2) + 2
        self.traces.append(dict(case=case, issue=issue, stop=issue+DWIDTH))
        if case == 'busy':
            self.update(D, case, eligible=False)
        elif case == 'last complement':
            self.update(F, case, mode='jitter')
        elif case == 'good':
            self.update(F, case, True, mode='jitter')
        require(self.t < issue + DWIDTH, 'replacement must fit inside D activity')
        self.emit(issue+DWIDTH+28-self.t)
        self.pop(D, 0xc00 | (0x33 << 1))

    def build(self):
        self.cold(legacy=True)
        self.cold(bad=True)
        self.cold()
        for i in range(6):
            self.diag(i, 0)
        self.update(F, 'unpaused', eligible=False)
        self.ctl(F, 2, 1)
        self.ctl(F, 1, E)
        self.update(F, 'linked', eligible=False)
        self.ctl(F, 1, 7)
        self.ctl(F, 3, 1)
        self.diag(F, 0x80)
        self.update(F, 'owned', eligible=False)
        self.ctl(F, 3, 8)
        self.ctl(F, 3, 0)
        self.diag(F, 0)
        self.ctl(7, 3, 0xb0+F, 0)
        self.ctl(7, 3, 0xc0+F, 0)
        for case in ('marker', 'partial', 'parity', 'timeout', 'wrong tag', 'last write',
                     'extra', 'dirty', 'late_close'):
            self.update(F, case, eligible=case!='parity',
                        mode=case if case in ('timeout', 'late_close') else 'fast')
            self.diag(F, 0)
        self.trial(F, False)
        self.ctl(D, 2, 1)
        self.reference('quiet')
        self.reference('busy')
        self.diag(D, 0)
        self.reference('last complement')
        self.diag(F, 0)
        self.trial(F, False)
        self.reference('good')
        self.diag(F, 0x30)
        self.trial(F, True)
        self.update(F, 'backup occupied', eligible=False, version=2)
        self.diag(F, 0x30)
        self.ctl(7, 3, 0xb0+F)
        self.diag(F, 0)
        self.ctl(7, 3, 0xb0+F, 0)
        self.trial(F, False)
        self.update(F, 'paired corruption')
        self.diag(F, 0)
        self.ctl(7, 3, 0xb0+F, 0)
        self.diag(F, 0)
        self.trial(F, False)
        self.update(F, 'recomputed', True)
        self.diag(F, 0x30)
        self.ctl(7, 3, 0xb0+F)
        self.diag(F, 0)
        self.trial(F, False)
        for i in range(6):
            if i not in (D, F):
                self.ctl(i, 2, 1)
            self.update(i, 'verified', True, mode='jitter' if i == A else 'fast')
            self.diag(i, 0x30)
            self.trial(i, True)
            self.ctl(7, 3, 0xc0+i)
            self.diag(i, 0x10)
            self.ctl(7, 3, 0xb0+i, 0)
        self.update(E, 'trial fault', True, version=2)
        self.diag(E, 0x20)
        self.push(E)
        self.ctl(E, 2, 2)
        self.emit(16)
        self.diag(E, 0x1020)
        self.ctl(E, 3, 9, 0)
        self.ctl(7, 3, 0xb0+E, 0)
        self.pop(E, 0x608)
        self.ctl(7, 3, 0xb0+E, 0)
        self.ctl(E, 3, 9)
        self.diag(E, 0x20)
        self.ctl(7, 3, 0xb0+E)
        self.diag(E, 0x10)
        self.trial(E, True)
        self.ctl(A, 2, 0)
        self.ctl(B, 2, 0)
        self.window('legacy arm A/B', frame(A, 0, 0, 1, 0xa5), 1)
        self.ctl(A, 2, 1, 0)
        self.update(A, 'armed', eligible=False)
        self.diag(A, 0x10)
        self.update(C, 'reset')
        self.window('cold commands refused', frame(C, 2, value=0x5a), 0, live=False)
        self.cold()
        for i in range(6):
            self.diag(i, 0)
        self.ctl(C, 2, 1)
        self.trial(C, False)
        self.emit(9, active=False)
        return dict(mhz=self.mhz, clocks=self.t, stim_sha256=digest(self.stim),
                    calls=self.calls, reference=self.traces)


def freeze(plan):
    return (json.dumps(plan, indent=2, sort_keys=True)+'\n').encode()


def single_attempt(exchange, intended):
    """One exchange. A missing close receipt leaves the active bank uncertain."""
    observed, ack = exchange()
    if ack not in (0, 1):
        return 'lost-session'
    if not ack:
        return 'refused'
    return 'confirmed' if observed == intended else 'hold-for-rollback'


def sample(bits_out, call):
    """Post-negedge records indexed from zero. The UI synchronizer takes three edges."""
    t = call['first']
    buf = bytearray()
    for k in range(call['length']):
        dt = period(call['mode'], k)
        at = t+3
        bit = bits_out[at]
        if bits_out[at:at+dt].count(bit) != dt:
            raise ValueError((call['label'], 'unstable serial reply', k, at))
        buf.append(48+bit)
        t += dt
    require(t == call['close'], 'serial framing')
    return buf.decode()


def check(directory, plan):
    raw = (directory / 'out.hex').read_bytes()
    require(len(raw) == 7*plan['clocks'], ('wrong capture length', len(raw), plan['clocks']))
    serial = bytearray()
    parallel = array('I')
    for t, row in enumerate(raw.splitlines()):
        if not re.fullmatch(b'[0-9A-Fa-f]{6}', row):
            raise ValueError(('malformed pins', t, row))
        x = int(row, 16)
        serial.append((x >> 16) & 1)
        parallel.append(x & ~SERIAL)
    require(len(serial) == plan['clocks'], 'missing clocks')
    echoes = replies = refusals = acknowledged = 0
    paired = lost = None
    flips = set()
    acceptance = {}
    for number, c in enumerate(plan['calls']):
        label = c['label']
        ack = c['ack']
        if ack is None:
            require(serial[c['close']:c['close']+9] == bytes(9), 'reset receipt')
            continue
        got = sample(serial, c)
        if c['phase'] is not None:
            word = int(got[:18], 2)
            require(word >> 15 == 0 and word >> 14 == c['phase'] and
                    not (bin(word).count('1') & 1), (number, label, 'phase/parity', hex(word), c['phase']))
            replies += 1
            if c['value'] is not None:
                require((word & 8191) == c['value'],
                        (number, label, 'frozen payload', hex(word & 8191), hex(c['value'])))
        at = c['close']+3
        observed_ack = serial[at]
        require(serial[at:at+4] == bytes([ack])*4, (number, label, 'ACK', at, observed_ack, ack))
        acknowledged += ack
        refusals += 1-ack
        if 'echo' in c:
            start = c['echo_start']
            actual = got[start:start+len(c['echo'])]
            if actual != c['echo']:
                offset = next((j for j, (a, b) in enumerate(zip(actual, c['echo'])) if a != b), len(actual))
                raise ValueError((number, label, 'echo mismatch', offset//16, 15-offset%16))
            echoes += len(actual)
            state = single_attempt(lambda: (actual, observed_ack), c['intended'])
            if label == 'replace F paired corruption':
                errors = [j for j, (a, b) in enumerate(zip(actual, c['intended'])) if a != b]
                require(errors == [4063] and state == 'refused' and observed_ack == 0, ('paired', errors, state))
                paired = dict(device_ack=observed_ack, host=state, row=253, bit=0)
                require(plan['calls'][number+3]['label'] == 'control 7/3/b5', 'no backup to roll back')
            elif label == 'replace F recomputed':
                require(actual == change(c['intended'],4063) and state == 'hold-for-rollback' and observed_ack==1, label)
                paired['retagged'] = dict(device_ack=observed_ack,host=state)
            elif ack:
                require(state == 'confirmed', (label, state))
                if label == 'replace F good':
                    # Offline transport mutation. Hide a positive ACK, never issue a retry.
                    attempts = []
                    def missing():
                        attempts.append(1)
                        return actual, None
                    lost = single_attempt(missing, c['intended'])
                    require(lost == 'lost-session' and len(attempts) == 1, 'unknown ACK replayed')
                if label.endswith(' verified'):
                    flips.add(label.split()[1])
        if label.startswith('replace '):
            acceptance[label] = observed_ack
    require(flips == set(NAMES) and lost and paired, 'missing proof cases')

    # Ignore only the serial reply. Check every other output and enable every cycle.
    expected = array('I', [PARK])*plan['clocks']
    for ref in plan['reference']:
        for k in range(DWIDTH):
            # D's four-PIN pattern has a 205-clock hold per command.
            slot = (k//205) % 4
            expected[ref['issue']+k] = (PARK ^ (0x800000 if slot < 2 else 0)) | (0x400 if slot in (1, 2) else 0)
    if parallel != expected:
        t = next(j for j,(a,b) in enumerate(zip(parallel,expected)) if a != b)
        raise ValueError(('unexpected nonserial output', t, hex(parallel[t]), hex(expected[t])))
    traces = {}
    for r in plan['reference']:
        capture = parallel[r['issue']:r['stop']]
        traces[r['case']] = digest(b''.join(v.to_bytes(3,'big') for v in capture))
    require(len(set(traces.values())) == 1 and len(traces) == 4, 'D trace drift')
    return dict(status='PASS', mhz=plan['mhz'], clocks=len(serial), accepted=acknowledged,
                refused=refusals, replies=replies, echo_bits=echoes,
                verified_lanes=sorted(flips), paired=paired, masked_ack_decision=lost,
                replacement_ACKs=acceptance, D_clocks_each=DWIDTH, D_parallel_sha256=traces,
                stim_sha256=plan['stim_sha256'], capture_sha256=digest(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['generate', 'check'])
    parser.add_argument('directory', type=Path)
    parser.add_argument('--mhz', choices=[60, 90], type=int, default=90)
    args = parser.parse_args()
    folder = args.directory
    suite = Suite(args.mhz)
    plan = suite.build()
    manifest = freeze(plan)
    if args.action == 'generate':
        folder.mkdir(exist_ok=True, parents=True)
        for name in ('stim.txt', 'plan.json', 'out.hex'):
            require(not (folder / name).exists(), ('use a fresh run directory', name))
        for name, data in [('stim.txt', suite.stim), ('plan.json', manifest)]:
            with (folder / name).open('xb') as f:
                f.write(data)
        result = {k:plan[k] for k in ('mhz', 'clocks', 'stim_sha256')}
        result.update(plan_sha256=digest(manifest), windows=len(plan['calls']))
    else:
        require((folder/'stim.txt').read_bytes() == suite.stim, 'stimulus differs')
        require((folder/'plan.json').read_bytes() == manifest, 'plan differs')
        result = check(folder, plan)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()

