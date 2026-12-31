"""Small software check of the assembled instructions. No wrapper or HDL."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import case
from wire import need


def program(image, lane):
    base = 6+512*lane
    return [case.asm.decode(int.from_bytes(image[i:i+2], 'big')) if image[i:i+2] != b'\xff\xff'
            else ('pad',) for i in range(base, base+512, 2)]


def execute(rom, issue, samples, state=0, payload=0):
    """Interpret only the used words, from first issue to terminal or fault."""
    pc = x = rx = crc = left = 0
    tick, ret, changes = issue, None, []

    def stop(fault, new=state):
        changes.append((tick, 1))
        return new, fault, fault or rx, changes, tick

    while tick-issue < 65533:
        op, *a = rom[pc]
        pc += 1
        cost = 1
        if op in ('WAIT', 'TEST', 'TAKE'):
            pin, value, n = a
            if op == 'WAIT':
                limit = tick+64*n
                while tick < limit and (samples[tick-2] >> pin) & 1 != value:
                    tick += 1
                if tick == limit:
                    return stop(1)
            elif op == 'TEST':
                if (samples[tick-2] >> pin) & 1 != value:
                    return stop(2)
                cost = n
            else:
                need(value == 0, 'only MSB')
                rx = ((rx << 1) | ((samples[tick-2] >> pin) & 1)) & 255
                cost = n
        elif op == 'DELAY':
            cost, = a
        elif op == 'CALL':
            need(ret is None and not left, 'nested call')
            ret, pc, cost = pc, a[0], 2
        elif op == 'RET':
            need(ret is not None and not left, 'bad return')
            pc, ret, cost = ret, None, 2
        elif op == 'LOOP':
            if not left:
                left, lo, hi = a[0], a[1], pc-1
            need(hi == pc-1, 'nested loop')
            left -= 1
            if left:
                pc, cost = lo, 2
        elif op in ('JMP', 'J1', 'JXZ'):
            if op == 'JMP' or (op == 'J1' and rx & 1) or (op == 'JXZ' and not x):
                pc, cost = a[0], 2
                if left and not lo <= pc <= hi:
                    left = 0
        elif op == 'PLOAD':
            need(a == [0], 'state')
            x = state
        elif op == 'X_PAYLOAD':
            x = payload
        elif op == 'LDX':
            x, = a
        elif op == 'ADDI':
            x = (x+a[0]) & 255
        elif op == 'XORI':
            x ^= a[0]
        elif op == 'ANDI':
            x &= a[0]
        elif op == 'X_XOR_RX':
            x ^= rx
        elif op == 'RX_X':
            rx = x
        elif op == 'X_RX':
            x = rx
        elif op == 'CRC_HI_X':
            crc = (crc & 255) | (x << 8)
        elif op == 'CRC_LO_X':
            crc = (crc & 0xFF00) | x
        elif op == 'X_CRC_LO':
            x = crc & 255
        elif op == 'X_CRC_HI':
            x = crc >> 8
        elif op == 'CRCP':
            crc = (crc << 1) & 0xFFFF  # No POLY writes
        elif op == 'CRC8':
            bit = ((x >> a[0]) ^ (crc >> 7)) & 1
            crc = ((crc << 1) & 255) ^ (7 if bit else 0)
        elif op == '.BAD_COMMAND':
            return stop(4)
        elif op == 'MASK':
            need(a[:2] == [0, 7], 'mask')
            changes.append((tick, a[2]))
            cost = a[3]
        elif op == 'PIN':
            need(a[0] == 0, 'pulse')
            changes.append((tick, a[1]))
            cost = a[2]
        elif op in ('PSTORE', 'HALT'):
            need(not left and ret is None, 'return')
            return stop(0, x if op == 'PSTORE' else state)
        else:
            raise ValueError(op)
        tick += cost
    raise ValueError('watchdog')


def waveform(size, changes):
    out = bytearray(b'\1'*size)
    for (a, level), (z, _) in zip(changes, changes[1:]):
        need(0 <= a <= z < size, 'edge', a, z)
        out[a:z] = bytes([level])*(z-a)
    return out


def schedule(image, b, windows):
    rx = bytes((v >> 11) & 3 for v in b.stim)
    jobs = case.inputs(b, windows)
    rom = program(image, 0)
    state, edges, records = 0, [], []
    for i, (w, j) in enumerate(zip(windows, jobs)):
        issue = b.calls[1+len(case.SEEDS)+4*i]['close']+3
        state, fault, result, changes, done = execute(rom, issue, rx, state)
        need(done < w.end, 'overrun', j.name)
        need((fault, state) == (j.fault, j.after.receipt()), 'state or fault', j.name)
        edges.extend(changes)
        records.append((0x600 if fault else 0xC00) | (result << 1))
    tx = waveform(len(b), edges)
    case.responses(tx, jobs)
    issue, edges, checks = b.calls[1]['close']+3, [], []
    for seed in case.SEEDS:
        _, fault, result, changes, done = execute(program(image, 1), issue, rx, payload=seed)
        need(not fault, 'B fault')
        checks.append(0xC00 | (result << 1))
        edges.extend(changes)
        issue = done+3
    need(windows[-1].end < done < b.calls[-1-len(checks)]['first'], 'load coverage')
    load = waveform(len(b), edges)
    case.load_check(load, case.busy(b))
    return jobs, tx, load, records, checks


def sweeps(rom):
    """Vary received fields with correct CRCs, then perturb isolated line cells."""
    from wire import BIT, ACK, DATA0, DATA1, IN, OUT, SETUP, encode

    def cells(levels):
        return b''.join(bytes([v])*BIT for v in levels)

    def attempt(state, token, follow=b'', delay=80):
        rx = b'\1'*60 + cells(token) + b'\1'*delay + cells(follow) + b'\1'*6200
        new, fault, result, edges, _ = execute(rom, 0, rx, state)
        need(result == (fault or new), 'receipt')
        return new, fault, waveform(len(rx), edges).rstrip(b'\1')

    def silent(state, token, follow=b''):
        new, fault, driven = attempt(state, token, follow)
        need(new == state and fault and not driven, 'not silent', state, token, follow)

    request_count = aliases = disturbed = 0
    for addr, base in ((0, 0), (5, 128)):
        busy = base+8
        for field in range(2048):
            if field != addr:
                silent(busy, encode(IN, field))
                aliases += 1
        setup = encode(SETUP, addr)
        for length in range(256):
            packet = encode(DATA0, bytes((128, 6, 0, 1, 0, 0, length, 0)))
            if length in (8, 18):
                new, fault, drive = attempt(busy, setup, packet)
                need(not fault and new == base+(3 if length == 8 else 7) and drive, 'read length')
            else:
                silent(busy, setup, packet)
            request_count += 1
        for value in range(128):
            packet = encode(DATA0, bytes((0, 5, value, 0, 0, 0, 0, 0)))
            if value == 5 and not addr:
                new, fault, drive = attempt(busy, setup, packet)
                need(not fault and new == 127 and drive, 'pending address')
            else:
                silent(busy, setup, packet)
            request_count += 1

    # Test IN and status OUT from every reachable private state. Include
    # status retries after completion and premature OUT before the last ACK.
    stages = 0
    for addr, base in ((0, 0), (5, 128)):
        for phase in [0, 3, 4, 5, 7, 8, 9, 10] + ([127] if not addr else []):
            state = base+phase
            token = encode(IN, addr)
            if phase in (3, 7, 8, 9, 127):
                cursor = {3: 0, 7: 0, 8: 8, 9: 16, 127: 18}[phase]
                reply = encode(DATA0 if phase == 8 else DATA1, case.DEVICE[cursor:cursor+8])
                gap = (2+len(reply))*BIT
                reference = b'\1'*(60+(len(token)+2)*BIT)+cells(bytes(x | 4 for x in reply))
                # The next WAIT issues five ticks after OE release. Sample
                # latency is two ticks. Qualify both sides of its 512-tick limit.
                for idle in (80, 136, 514, 515):
                    new, fault, drive = attempt(state, token, encode(ACK), gap+idle)
                    need(drive == reference, 'IN levels', state)
                    need((new, fault) == ((state+1, 0) if idle <= 514 else (state, 1)),
                         'ACK poll limit', state, idle)
            else:
                silent(state, token)
            out, status = encode(OUT, addr), encode(DATA1)
            if phase in (4, 5, 10):
                new, fault, drive = attempt(state, out, status)
                need(new == base+5 and not fault and drive, 'OUT status', state)
            else:
                silent(state, out, status)
            stages += 1

    def changes(packet):
        for i, level in enumerate(packet):
            for other in range(4):
                if level != other:
                    yield packet[:i]+bytes([other])+packet[i+1:]

    # Change one cell to each other two-pin state. A K-to-J inversion of the
    # first SYNC cell can defer WAIT, so include a complete subsequent packet.
    for state, token, follow in [
        (0, encode(SETUP, 0), encode(DATA0, bytes.fromhex('0005050000000000'))),
        (133, encode(SETUP, 5), encode(DATA0, bytes.fromhex('8006000100001200'))),
        (138, encode(OUT, 5), encode(DATA1)),
    ]:
        for wrong in changes(token):
            silent(state, wrong, follow)
            disturbed += 1
        for wrong in changes(follow):
            silent(state, token, wrong)
            disturbed += 1

    # An ACK fault is later than the IN response. The exact response survives
    # while the private state must remain at the same packet for a retry.
    for state, addr, size in [(127, 0, 35), (3, 0, 99), (135, 5, 99), (136, 5, 100), (137, 5, 52)]:
        token = encode(IN, addr)
        gap = (2+size+3)*BIT
        ack = encode(ACK)
        new, fault, driven = attempt(state, token, ack, gap)
        need(new == state+1 and not fault and driven, 'ACK')
        for wrong in changes(ack):
            new, fault, retry = attempt(state, token, wrong, gap)
            need(new == state and fault and retry == driven, 'damaged ACK advanced state', state)
            disturbed += 1
    print('Software sweeps passed,', aliases, 'other IN targets,', request_count,
          'request values,', stages, 'states,', disturbed, 'single-cell substitutions')


def review():
    _, image, b, windows = case.generate()
    jobs, tx, load, records, checks = schedule(image, b, windows)
    # Supply modeled queue answers to the checker. No wrapper or link model.
    def answer(value, accepted=True):
        return dict(accepted=accepted, value=value, tx_granted=bool(value & 2048),
                    rx_granted=bool(value & 1024))

    answers = [answer(0x800) for _ in checks]
    for value in records:
        answers.extend([answer(0x800), answer(value), answer(0, bool(value & 512)), answer(0x800)])
    answers.extend(answer(v) for v in checks+[0x800])
    case.receipts(answers, jobs)
    case.mutations(tx, jobs, answers, load)
    print('Software instructions passed,', len(jobs), 'A polls,', len(checks), 'B jobs, nine mutations')
    sweeps(program(image, 0))


if __name__ == '__main__':
    review()
