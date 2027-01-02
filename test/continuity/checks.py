"""Serial receipts, physical ownership and adversarial trace checks."""
from fixture import host, octets
from observe import bus, hdq, i2c, peers, require, uart
from scenario import DEPEND, PEERS


def receipts(b, raw):
    serial = raw[1::4]
    for c in b.calls:
        first = c['first']
        end = first + 4 * c['n']
        wire = ''.join(str(x & 1) for x in serial[first:end:4])
        ack = serial[c['close']] & 1
        if c['op'] == 'cold':
            host.boot_receipt(bytes.fromhex(c['image']), octets(wire), ack)
            session = host.Session()
            continue
        require(wire.startswith('000'), 'host prefix', first)
        reply = int(wire[3:18], 2)
        if c['op'] == 'swap':
            # The negative transfer changes only the final tag bit, so the
            # entire SRAM readback must match even on the refused attempt.
            bank = bytes.fromhex(c['bank'])
            echo = octets(wire[4114:8210])
            require(echo == bank, 'bank echo')
            sent = ''.join(str((x >> 9) & 1) for x in b.stim[first-3:end-3:4])
            delta = int(sent, 2) ^ int(host.replacement('F', bank), 2)
            require(delta == int(c.get('refused', False)), 'bank stimulus')
            result = session.replace('F', bank, lambda _: (reply, echo, ack))
            require(result == ('refused' if delta else 'matched'), 'bank acceptance')
            continue

        frame = host.Frame(**c['frame'])
        ans = session.receive(frame, reply, ack)
        require(ans.accepted, 'host ACK', first)
        if frame.rw & 2:
            require(ans.tx_granted, 'PUSH', first)
            if frame.lane == 5:
                require(frame.payload == 0, 'F payload')
        if c['snapshot'] is not None:
            require(ans.value == c['snapshot'], 'snapshot', first, ans.value)
        if c['byte'] is not None:
            require(ans.rx_granted and not ans.error and ans.byte == c['byte'],
                    'POP', first, ans.byte)


def negatives(raw, control, spans, switches, seed, last, pulses):
    """Change individual pin fields without modifying the receipt digests."""
    def reject(reason, predicate, *args):
        try:
            predicate(*args)
        except ValueError as error:
            if error.args[0] != reason:
                raise
        else:
            raise AssertionError('missed ' + reason)

    ext, oe = raw[::4], raw[2::4]
    # Substitute the *complete*, legal pre-update I2C read for the last one.
    # The external clock and command are identical. Keep DOUT unchanged.
    a, b = spans['restored']
    c, d = spans['survivor']
    require(ext[a:b] == ext[c:d], 'stale reply setup')
    old = oe[c:d]
    i2c(ext[a:b], old, True, seed)
    stale = bytes((new & ~32) | (prior & 32) for new, prior in zip(oe[a:b], old))
    reject('I2C byte', i2c, ext[a:b], stale, True, last)

    a, b = spans['read']
    master, device = bytearray(ext[a:b]), oe[a:b]
    t, w = pulses[0]
    master[t] &= ~32                  # same wire level with two owners
    reject('HDQ contention', hdq, master, device, 'read', last)
    master[t] |= 32

    def pulse(start, length):
        altered = bytearray(device)
        for i in range(t, t + w):
            altered[i] &= ~32
        for i in range(start, start + length):
            altered[i] |= 32
        return altered

    reject('HDQ response time', hdq, master, pulse(t-200, w), 'read', last)
    reject('HDQ pulse width', hdq, master, pulse(t, 480), 'read', last)

    tick = switches['install'][1]
    for offset, mask, reason in [(2, 1, 'peer OE'), (3, 128, 'peer DATA')]:
        changed = bytearray(raw)
        changed[4*tick+offset] ^= mask
        reject(reason, peers, control, changed)


def check(b, info, raw, control, pair):
    starts, spans, switches, (begin, end) = info
    require(len(raw) == 4 * len(b), 'sample count')
    receipts(b, raw)
    uart(raw, starts, PEERS)
    peers(control, raw)
    result = bus(raw, spans, pair)
    for t, (s, x) in enumerate(zip(b.stim, raw[::4])):
        expected = s & 255
        if s & DEPEND:
            expected = 0xdf | ((result[1] >> (s >> 20 & 7) & 1) << 5)
        if x != expected:
            raise ValueError('external driver', t, x, expected)
    if pair is None:
        require(all(s == 0x3fcff for s in b.stim[begin:end]), 'control activity')
    else:
        seed, last, pulses = result
        negatives(raw, control, spans, switches, seed, last, pulses)
        return seed, last
