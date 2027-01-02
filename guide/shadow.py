# SPDX-License-Identifier: Apache-2.0
"""Bind the sensor excerpts and the two saved SDA drivers to the same timeline."""
from contextlib import redirect_stdout
import gzip
import io
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'test/shadow'))
import case


SCL = 1 << 3


def excerpt(lesson):
    hz, runs, address, data = lesson
    # Native analyzer samples from idle through STOP. The first SDA level is high.
    edges = []
    t, level = 0, 1
    for state, length in runs:
        if state >> 1 != level:
            edges.append(t)
            level ^= 1
        t += length
    assert level == 1
    return dict(hz=hz, address=address, data=data, edges=edges, samples=t)


def load(folder, index, lesson, record):
    folder.mkdir()
    plan = case.schedule(folder, lesson)
    b, _, replay, _, actions = plan
    case.bench(folder)
    for name in ('stim.txt', 'boot.asm', 'calls.json', 'wired.sv'):
        assert case.run.sha(folder/name) == record[name], name
    path = folder/'out.hex'
    path.write_bytes(gzip.decompress((case.HERE/f'{index}.hex.gz').read_bytes()))
    assert case.run.sha(path) == record['trace']
    with redirect_stdout(io.StringIO()):
        pins = case.check(folder, path, plan)
    assert lesson[2:] == (record['address'], record['data'])
    assert len(pins) == record['clocks'] and not any(x & case.OE for x in pins[:replay])
    return pins, b.stim, replay, actions


def window(stim, pins, edges):
    # The view begins on SCL falling for the address ACK. Include the final
    # controller NACK on a read. Stop after one cell if the address went unanswered.
    start, end = edges[8], edges[-1]
    period = edges[1] - edges[0]
    assert all(y-x == period for x, y in zip(edges, edges[1:]))

    def transitions(samples, mask):
        return [t-start for t in range(start, end) if (samples[t-1] ^ samples[t]) & mask]

    rises = [t for t in range(edges[0], end) if stim[t] & SCL and not stim[t-1] & SCL]
    assert len(rises) == len(edges)-1 and len(rises) in (9, 18)
    assert all(stim[t-1] & SCL and not stim[t] & SCL for t in edges)

    def byte(bits):
        return int(''.join('1' if bit else '0' for bit in bits), 2)

    request = byte(stim[t] & case.SDA for t in rises[:8])
    external = None
    if not stim[rises[8]] & case.SDA:
        external = byte(stim[t] & case.SDA for t in rises[9:17])

    def driver(raw):
        # OE high pulls SDA low. Read the byte from the output at SCL rises.
        answer = None
        if raw[rises[8]] & case.OE:
            assert len(rises) == 18 and external is None
            answer = byte(not raw[t] & case.OE for t in rises[9:17])
        return dict(edges=transitions(raw, case.OE), answer=answer)

    assert all(not raw[start-1] & case.OE for raw in pins)
    diff = [t-start for t in range(start, end) if pins[0][t] != pins[1][t]]
    return dict(address=request >> 1, write=not request & 1, external=external,
                at=start, period=period, cells=len(rises)-8, clock=transitions(stim, SCL),
                drivers=[driver(raw) for raw in pins], changes=len(diff),
                first=diff[0] if diff else None)


def rows():
    receipt = case.HERE/'receipt.json'
    assert case.run.sha(receipt) == 'c6cbb1e41847cff20f279bb22c18ff1a80a7a6e9eb4d7be9bc45b8690db28b8c'
    record = json.loads(receipt.read_bytes())
    lessons = list(case.lessons())
    assert len(lessons) == len(record['runs']) == 2
    assert record['runs'][0]['boot.asm'] == record['runs'][1]['boot.asm']
    with tempfile.TemporaryDirectory() as td:
        runs = [load(Path(td)/str(i), i, lesson, record['runs'][i])
                for i, lesson in enumerate(lessons)]
    (a, stim, replay, actions), (b, other, offset, second) = runs
    assert replay == offset == record['same_input_from'] and stim[replay:] == other[offset:]
    assert len(actions) == len(second)
    events = []
    for left, right in zip(actions, second):
        assert left[2] == right[2]
        event = window(stim, (a, b), left[2])
        for driver, (address, expected, _) in zip(event['drivers'], (left, right)):
            assert address == event['address'] and driver['answer'] == expected
        events.append(event)
    diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    assert all(a[t] ^ b[t] == case.OE for t in diff)
    assert diff[0] == record['first_change'] == events[0]['at'] + events[0]['first']
    assert len(diff) == record['changes'] == sum(e['changes'] for e in events)
    return dict(lessons=[excerpt(lesson) for lesson in lessons], events=events,
                replay=replay, changes=len(diff), first=diff[0])


if __name__ == '__main__':
    print(json.dumps(rows(), separators=(',', ':')))
