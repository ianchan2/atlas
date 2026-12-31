"""Cross-check the measured reply clear with a separate sum of typical falling delays."""
from decimal import Decimal
import gzip
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMON = """fanout3944.A max_length3948.A wire13319.A wire13318.A
wire13317.A wire13316.A wire3947.A fanout3943.A fanout3932.A fanout3929.A
_35474_.B wire1995.A wire13161.A wire13160.A wire13159.A wire1994.A""".split()
ROUTES = {'ena': ['input1.A', '_36954_.A'] + COMMON,
          'rst_n': ['input2.A', '_36954_.B'] + COMMON}


def falling(last):
    ps = Decimal(last.split(':')[1])*1000
    assert ps == int(ps)
    return int(ps)


def measure():
    selected = set(ROUTES['ena'] + ROUTES['rst_n'])
    arcs, nets = {}, {}
    with gzip.open(HERE/'routed.sdf.gz', 'rt') as stream:
        for line in stream:
            fields = line.split()
            if len(fields) < 2:
                continue
            if fields[0] == '(INSTANCE':
                cell = fields[1].rstrip(')')
            elif fields[0] == '(INTERCONNECT':
                src, sink = fields[1:3]
                if sink in selected or sink == 'uo_out[0]':
                    assert sink not in nets
                    nets[sink] = src, falling(fields[-1])
            elif fields[0] == '(IOPATH':
                sink = cell + '.' + fields[1]
                if sink in selected:
                    assert sink not in arcs
                    arcs[sink] = cell + '.' + fields[2], falling(fields[-1])
    times = {}
    for port, route in ROUTES.items():
        source, delay = port, 0
        for sink in route:
            assert nets[sink][0] == source
            source, arc = arcs[sink]
            delay += nets[sink][1] + arc
        assert nets['uo_out[0]'][0] == source
        times[port] = delay + nets['uo_out[0]'][1]
    assert times == {'ena':2433, 'rst_n':2444}
    return min(times.values())


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable Python assertions')
    delay = measure()
    for name in ('mixed', 'live_memory'):
        data = json.loads((HERE/'capture'/(name+'.json')).read_bytes())
        event = data['clear_event']
        assert event['after_fall_ps'] == delay
        print(name, 'tick', event['tick'], 'terminal reply clear after', delay, 'ps')
