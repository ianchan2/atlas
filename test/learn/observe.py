# SPDX-License-Identifier: Apache-2.0
"""Observe resolved SCL, SDA and driver ownership throughout a bus transaction."""
from array import array


def observe(stim, pins, request, reply, speed, overrun):
    # 0 = released, 1 = controller pull-down, 2 = target pull-down.
    previous = 0
    high = True
    boundary = 300 if speed == 100 else 60
    low = 306 if speed == 100 else 90
    window = []
    groups = []
    edges = []
    setup = []
    periods = []
    start = stop = fall = rise = None
    for t, (s, p) in enumerate(zip(stim, pins)):
        assert s >> 8 == 0x3fc and not p & 0x8ff, ('clock or host', t)
        scl = bool(s & 8)
        drive = int((s & 32) == 0) + (2 if p & 0x2000 else 0)
        assert drive != 3, ('dual drive', t)
        if high != scl:
            assert drive == previous, ('SDA edge on clock', t)
            if scl:
                assert low <= t-fall <= low + (0 if speed == 100 else 6), ('low', t)
                setup.append(t-last)
                assert setup[-1] >= (15 if speed == 100 else 6), ('setup', t)
                rise = t
                window.append((drive, fall, rise))
            else:
                if not window:
                    assert t-start == boundary, ('START hold', t)
                else:
                    assert 0 <= t-rise-(294 if speed == 100 else 60) <= (0 if speed == 100 else 4)
                    periods.append(t-fall)
                fall = last = t
                changed = 0
        elif drive != previous:
            if scl:
                assert {previous, drive} == {0, 1}, ('unstable SDA', t)
                if start is not None:
                    assert window and t-rise == boundary, ('setup for boundary', t)
                    assert window[-1][0] == previous
                    groups.append(window)
                    window = []
                if drive == 1:
                    assert stop is None and t >= 282
                    start = t
                else:
                    assert start is not None and stop is None
                    stop = t
            else:
                # A handover can change each driver's state once.
                delta = drive ^ previous
                assert not changed & delta, ('glitch', t)
                changed |= delta
                assert t-fall <= (207 if speed == 100 else 54), ('late', t)
                last = t
                if delta & 2:
                    edges.append(t-fall)
        previous, high = drive, scl
    assert stop and len(stim)-stop >= 282 and not window and high and previous == 0
    assert len(groups) == len(request)
    for i, cells in enumerate(groups):
        # Last rise prepares Sr or P. Each nine-clock word has one ACK cell.
        assert (len(cells)-1) % 9 == 0
        tx = request[i]
        rx = reply if i == len(groups)-1 else b''
        assert len(cells) == 9*(len(tx)+len(rx))+1
        octets = []
        for j in range(0, len(cells)-1, 9):
            controller = j < 9*len(tx)
            byte = 0
            for d, _, _ in cells[j:j+8]:
                assert d in (0, 1 if controller else 2), ('SDA owner', i, j)
                byte = (byte << 1) | (d == 0)
            octets.append(byte)
            last_word = j+10 == len(cells) and i+1 == len(groups)
            ack = 0 if last_word and not overrun else (2 if controller else 1)
            assert cells[j+8][0] == ack, ('ACK/NACK', i, j)
        assert bytes(octets[:len(tx)]) == tx, ('controller bytes', octets, tx)
        assert bytes(octets[len(tx):]) == rx, ('target bytes', octets, rx)
    return groups, edges, setup, periods


def challenge(stim, pins, request, reply, speed, overrun):
    args = request, reply, speed, overrun
    groups, edges, setup, periods = observe(stim, pins, *args)
    cells = groups[-1]

    def invert(index, reason):
        # Toggle the target driver's complete clock cell. Place both transitions
        # in the low phase even if this creates a different run of equal bits.
        changed = array('I', pins)
        _, f, _ = cells[index]
        _, g, end = cells[index+1]
        for t in range(f, end):
            drive = (cells[index-1][0] == 2 if t < f+12 else
                     cells[index][0] != 2 if t < g+12 else cells[index+1][0] == 2)
            changed[t] = (pins[t] & ~0x2000) | (0x2000 if drive else 0)
        try:
            observe(stim, changed, *args)
        except AssertionError as e:
            assert e.args[0][0] == reason, e
        else:
            raise AssertionError(('accepted corrupted target output', reason))

    # Delete a genuine ACK or forge the refused command's final ACK.
    invert(9*len(request[-1])-1, 'ACK/NACK')
    if reply:
        invert(9, 'target bytes')
    return edges, min(setup), (min(periods), max(periods))
