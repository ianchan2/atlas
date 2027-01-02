# SPDX-License-Identifier: Apache-2.0
"""An RTL-only witness of the terminal instruction on each lane."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def witness(folder):
    body = (HERE.parent/'pins.sv').read_text()
    assert body.count('    initial begin') == 1
    lanes = ','.join(f'chip.bank[{i}].done' for i in reversed(range(6)))
    probe = '''    integer events;
    wire [5:0] terminal = {''' + lanes + '''};
    always @(posedge clk) begin
        if (rst_n && ena && |terminal) $fdisplay(events, "%0d %02x", n, terminal);
    end
    initial begin
        events=$fopen("finish.txt","w");
        if (!events) $fatal(1, "event log");'''
    path = folder/'probe.sv'
    path.write_text(body.replace('    initial begin', probe))
    return path


def finishes(folder):
    events = [[] for _ in range(6)]
    for line in (folder/'rtl/finish.txt').read_text().splitlines():
        t, mask = line.split()
        for i in range(6):
            if int(mask, 16) & (1 << i):
                events[i].append(int(t))
    return events


def check(folder, label, windows, model):
    if model == 'candidate':
        return limits(finishes(folder), label, windows)
    record = json.loads((HERE/'finishes.json').read_bytes())[label]
    if model == 'rtl':
        assert finishes(folder) == record
    limits(record, label, windows)


def limits(record, label, windows):
    expected = [[],[],[],[],[],[]]
    for w in windows:
        starts = [w['load'] + 200 + j*4200 for j in range(8)]
        for i in range(5):
            expected[i].extend(starts + w['origins'])
        if label != 'quiet':
            expected[5].extend(w['origins'])
    assert len(record) == 6
    for i,(series,starts) in enumerate(zip(record, expected)):
        assert len(series) == len(starts)
        offsets = [t-s for t,s in zip(series, starts)]
        assert all(0 <= delta < 3200 for delta in offsets)
        if i == 5 and offsets:
            print('RTL terminal ticks after origin', label, min(offsets), 'through', max(offsets))
