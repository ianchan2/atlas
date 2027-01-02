# SPDX-License-Identifier: Apache-2.0
"""Synthetic peer for clean calibration only. No Draw traffic or learner imports."""


def data(edges, t, width, coding, lsb, octet):
    """Append low intervals, merging adjacent runs. Both lines idle high."""
    for i in range(8):
        one = octet & (1 << (i if lsb else 7-i))
        if coding == 0:
            a, b = (t, t) if one else (t, t + width)
        elif coding == 1:
            a, b = t, t + (width//4 if one else 3*width//4)
        else:
            half = t + width//2
            a, b = (t, half) if one else (half, t + width)
        if a != b:
            if edges[-1] == a:
                edges[-1] = b
            else:
                edges.extend((a, b))
        t += width
    return t


def capture(p, values, errors=()):
    """One fresh session. Optionally spoil the check on selected zero-based jobs."""
    T, S = p['T'], p['S']
    last = 0
    rows = []
    for j, x in enumerate(values):
        start = 97 + j % 13
        request = [start, start+T]
        at = start + 2*T
        for value in (x, x ^ p['check'] ^ int(j in errors)):
            at = data(request, at, T, p['input'], p['lsb_in'], value)
        reply = []
        if j not in errors:
            t = at + 2*T + p['gap']
            reply = [t, t+S]
            data(reply, t+S, S, p['output'], p['lsb_out'], x ^ last ^ p['salt'])
            last = x
        rows.append(dict(x=x, request=request, reply=reply))
    return rows
