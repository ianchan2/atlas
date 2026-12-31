"""Compare subcycle delays between the recorded 90 MHz mixed control windows."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import ARCHIVE, EXT, coverage, exercise
from edges import _bits, _events

if not __debug__:
    raise SystemExit('Enable Python assertions')


def compare(raw, starts, clocks, mask):
    """Index changes by relative rising edge, physical bit and direction."""
    left, right = {}, {}
    state = 0xf20000  # mixed and switch are held clear through tick 11
    for tick, delay, pins in _events(raw):
        for start, target in zip(starts, (left, right)):
            if start <= tick < start + clocks:
                for bit in _bits(mask & (pins ^ state)):
                    key = tick - start, bit, pins >> bit & 1
                    assert key not in target
                    target[key] = delay
        state = pins
    assert left and left.keys() == right.keys()
    delta = [abs(d - right[key]) for key, d in left.items()]
    return dict(transitions=len(delta), different=sum(bool(x) for x in delta),
                max_delta_ps=max(delta), latest_ps=max(*left.values(), *right.values()))


def responder(raw, result):
    """Check UART output enables, including silence and recovery, from event records."""
    state = 0xf20000
    uart, host = [], {}
    for tick, delay, pins in _events(raw):
        if (state ^ pins) & 0x1000:
            uart.append((tick, (pins >> 12) & 1, delay))
        if (state ^ pins) & pins & 0x10000:
            host[tick] = delay
        state = pins
    wanted = []
    for name, byte, clocks in (('control',0x96,180), ('one_bit',0x96,180), ('fast',0x18,90)):
        # Start bit, LSB first, stop bit. A low symbol enables the sink.
        start = result['windows'][name]['tick']
        last = 1
        for j, bit in enumerate([0, *[(byte >> i) & 1 for i in range(8)], 1]):
            if bit != last:
                wanted.append((start+j*clocks, 1-bit))
            last = bit
    assert [(t,level) for t,level,_ in uart] == wanted
    for level in (1,0):
        times = [d for _,v,d in uart if v == level]
        print('UIO4', 'sink' if level else 'release', len(times), 'events, ps', sorted(set(times)))
    for key in ('fault_pop','swap_ack'):
        tick = result[key]
        print(key, 'ACK tick', tick, 'after rise, ps', host[tick])


def main():
    summary, raw, _ = exercise('mixed', 90, coverage(None), None)
    assert summary == json.loads((ARCHIVE / 'mixed.json').read_bytes())
    result = json.loads((EXT / 'mixed/capture/decision.txt').read_bytes())
    responder(raw, result)
    for window in result['isolation']:
        print(*window['pair'], compare(raw, window['starts'], window['ticks'], int(window['mask'],16)))


if __name__ == '__main__':
    main()
