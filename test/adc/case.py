# SPDX-License-Identifier: Apache-2.0
"""A real SPI client, an event consumer and a live program change on another lane."""
from array import array
from contextlib import contextmanager
from pathlib import Path
import argparse
import gzip
import json
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT/'test'), str(ROOT/'test/round')]
from fixture import Bench, host, join, receive
from interop.transport import simulator, pipe
from examples.extensions import run
from load_prefix import load_headers
import services

KEYS = (9, 10, 41, 42)
STEP = 4600
MISO = 1 << 17
EVENT = 1 << 20
NEIGHBORS = 0xfed7d7
ARM = 7


def crc(data):
    n = 0
    for v in data:
        n ^= v
        for _ in range(8):
            n = ((n << 1) ^ (7 if n & 128 else 0)) & 255
    return n


def body(addr, value):
    return bytes([128] + ([0] if addr & 32 else []) + [value])


def packet(addr, value):
    if value is None:
        return bytes([addr | 64]) + bytes(len(body(addr,0)) + 1)
    data = bytes([addr]) + body(addr, value)
    return data + bytes([crc(data)])


@contextmanager
def controller(vendor):
    if vendor is None:
        yield None
        return
    from build import build
    with tempfile.TemporaryDirectory() as d:
        client = build(vendor, Path(d))
        with pipe(d, [str(client)]) as child:
            yield child


def exchange(client, line):
    client.stdin.write(line+'\n')
    client.stdin.flush()
    result = client.stdout.readline()
    if not result:
        raise RuntimeError('driver closed the channel')
    return result.strip()


def firmware(name='A.asm'):
    lanes = services.source()
    lanes['A'] = (HERE/name).read_text()
    lanes['B'] = '''.lane B
PAYLOAD
PIN UO4 LOW 24
bit:
SEND UO4 LSB 22
LOOP 8 bit
DELAY 1
PIN UO4 HIGH 24
HALT
'''
    _, (cold, _) = join(lanes, armed=True)
    lanes['F'] = (HERE.parent/'round/7.asm').read_text()
    _, (warm, _) = join(lanes, armed=True)
    swapped = host.extract_bank('F', cold, warm)
    assert warm == cold[:-512] + swapped
    return cold, swapped


class Others:
    """Use just the three independently armed neighbors C, D and E."""
    def __init__(self,b):
        self.b = b

    def overlay(self,t,n,ui_mask=0,pad_mask=0):
        if ui_mask & 0xc0 or pad_mask & 0xc6:
            self.b.overlay(t,n,ui_mask=ui_mask,pad_mask=pad_mask)


def stimulus(b, start, tx, action):
    wire = bytearray(tx)
    sent = 8*len(wire)
    if action == 'bad':
        wire[-1] ^= 4
    if action == 'prefix':
        wire[1] ^= 1
        wire[-1] = crc(wire[:-1])
    if action == 'cut':
        sent -= 1
    if action == 'short':
        sent = 13
    b.overlay(start+20, 40 + 100*sent - 50 + 70, ui_mask=8)
    for j in range(sent):
        t = start+60+100*j
        b.overlay(t,50,ui_mask=16)
        if not wire[j//8] & (128 >> (j%8)):
            b.overlay(t,100,pad_mask=1)
    return sent


def sample(raw, start, count):
    # Latch the answer one tick before the controller's rising edge.
    result = bytearray([255])*((count+7)//8)
    for j in range(count):
        t = start+60+100*j
        if not raw[t+49] & MISO:
            result[j//8] ^= 128 >> (j%8)
        assert raw[t+44] & MISO == raw[t+49] & MISO
    return result


def plan():
    # Seven complete requests, responses and neighbor windows inside the load.
    yield 9, 0x41, 'ok'
    yield 9, None, 'ok'
    yield 41, 0xb6, 'ok'
    yield 41, None, 'ok'
    yield 9, 0x33, 'cut'
    yield 9, None, 'ok'
    yield 42, 0xea, 'ok'
    for i, a in enumerate(KEYS):
        yield a, 0x83 ^ (37*i), 'ok'
        for action in ('bad', 'short', 'prefix', 'cut'):
            yield a, 0xf2 ^ (41*i), action
            yield a, None, 'ok'
        yield a, None, 'return_crc'
        yield a, None, 'ok'
    # UI5 prevents B from launching. Slot and queue must commit together.
    yield 10, 0x11, 'hold'
    yield 10, 0x72, 'hold'
    yield 10, 0xd6, 'full'
    yield 10, None, 'release'
    yield 10, 0xd6, 'ok'
    yield 10, None, 'ok'


def audit(raw, gold, posts):
    # Check every UART start, bit, interframe gap and release using the SPI writes.
    decoded = []
    for window, expected, first in posts:
        at = window
        for index,v in enumerate(expected):
            t = next(k for k in range(at,window+STEP) if not raw[k]&EVENT)
            assert t == first + index*244, (t,first,index)
            for j,bit in enumerate('0'+f'{v:08b}'[::-1]):
                if bit == '0':
                    for k in range(t+24*j, t+24*(j+1)):
                        gold[k] &= ~EVENT
            decoded.append((t,v))
            at = t+240
    for t,(observed,wanted) in enumerate(zip(raw,gold)):
        if (observed ^ wanted) & NEIGHBORS & ~MISO:
            raise ValueError(f'clock {t} saw {observed:06x}, wanted {wanted:06x}')
    return decoded


def record(folder, model, kit, vendor, install):
    from peer import cases
    folder.mkdir()
    key = 'change' if install else 'control'
    out = folder/'out.hex'
    if model == 'saved':
        out.write_bytes(gzip.decompress((HERE/(key+'.hex.gz')).read_bytes()))
    image, bank = firmware()
    b = Bench(60)
    b.boot(image)
    b.cmd(host.arm_listener())
    for lane in 'CDE':
        b.cmd(host.service(lane,5))

    def control(frame,**kw):
        if install:
            b.cmd(frame,**kw)
        else:
            b.tick(96)

    control(host.debug('F','pause'))
    control(host.diagnostic('F'))
    control(host.transaction('F'),snapshot=5)
    base = len(b)
    if install:
        b.replace('F',bank)
    else:
        b.tick(32928)
    assert len(b)-base == 32928
    state = dict.fromkeys(KEYS,0)
    uart = []
    traffic = []
    spi = []
    nrzi = []
    raw = array('I')
    replies = []
    held = []

    with controller(vendor) as client, simulator(folder,model,kit) as clock:
        def advance(count):
            clock(b.stim[:count])
            with out.open('rb') as f:
                f.seek(7*len(raw))
                raw.extend(int(x,16) for x in f.read(7*(count-len(raw))).splitlines())
            assert len(raw) == count

        for i,(addr,value,action) in enumerate(plan()):
            if i == ARM:
                control(host.diagnostic('F'))
                control(host.transaction('F'),snapshot=0x35)
                control(host.debug('F','resume'))
            task = cases(7)[i-ARM] if ARM <= i < ARM+8 else None
            if task:
                control(host.transaction('F',tx=task['tx']),snapshot=0x800)
            start = base+i*STEP if i < ARM else b.tick(STEP)
            if action in ('hold','full'):
                b.overlay(start,STEP,ui_mask=32)
            if install and task:
                for t,n,pin in task['drive']:
                    b.overlay(start+t,n,pad_mask=1<<pin)
                nrzi.extend((start+t,n,pin) for t,n,pin in task['reply'])
            batch = services.exchange(Others(b),start,i)
            traffic.extend(v for v in batch if v[0] in (14,21,23))
            tx = packet(addr,value)
            if client:
                line = f'R {addr:02x}' if value is None else f'W {addr:02x} {body(addr,value).hex()}'
                actual = bytes.fromhex(exchange(client,line))
                assert actual == tx
                tx = actual
            count = stimulus(b,start,tx,action)
            advance(start+STEP)
            rx = sample(raw,start,count)
            last = start+10+100*count
            expected = bytearray([255])*len(tx)
            if value is None:
                result = body(addr,state[addr])
                expected[1:-1] = result
                expected[-1] = crc(tx[:1]+result)
                assert rx == expected, (i,addr,action,rx.hex(),expected.hex())
                if action == 'return_crc':
                    rx[-1] ^= 1
                assert bool(crc(tx[:1]+rx[1:])) == (action == 'return_crc')
                status = 'CRC' if action == 'return_crc' else 'OK '+result.hex()
            else:
                assert all(v==255 for v in rx)
                rx.extend(bytes([255])*(len(tx)-len(rx)))
                status = 'OK'
                if action in ('hold','ok'):
                    state[addr] = value
            if client:
                assert exchange(client,rx.hex()) == status
            if action == 'ok' and value is not None:
                uart.append((start,[value],last+59))
            if action == 'hold':
                held.append(value)
            if action == 'release':
                uart.append((start,held,start+5))
            spi.append((start,last,expected))
            replies.append([start,tx.hex(),action,status])
            if task:
                control(host.transaction('F',pop=True),byte=task['rx'])
                control(host.transaction('F',pop=True),snapshot=0x800)
        for i,lane in enumerate('CDE',2):
            b.cmd(host.diagnostic(lane))
            b.cmd(host.transaction(lane),snapshot=0xc0+i)
        b.tick(12,enable=False,rst_n=False)
        advance(len(b))
    b.save(folder)
    load_headers(folder,out)
    receive(folder,out)
    gold = services.expected(len(b),traffic)
    for t,n,pin in nrzi:
        for k in range(t,t+n):
            gold[k] |= 1 << (8+pin)
    events = audit(raw,gold,uart)
    for start,last,expected in spi:
        for j in range(8,len(expected)*8):
            if expected[j//8] & (128 >> (j%8)):
                continue
            at = start+60+100*j+3
            for k in range(at, min(last+6, at+100)):
                gold[k] &= ~MISO
    for t,(a,g) in enumerate(zip(raw,gold)):
        if (a ^ g) & 0xfeffff:
            raise ValueError(f'pin mismatch on clock {t} observed {a & 0xfeffff:06x}, expected {g:06x}')
    print(model,key,len(b),'clocks,',len(spi),'transfers,',events,flush=True)
    hashes = {p:run.sha(folder/p) for p in ('stim.txt','calls.json','out.hex')}
    return raw,b.stim,dict(hashes=hashes,clocks=len(b),events=[list(v) for v in events],
                           load=base,transfers=replies)


def test(parent,model,kit,vendor):
    rows = {}
    traces = []
    for install,name in ((True,'change'),(False,'control')):
        raw,stim,row = record(parent/name,model,kit,vendor,install)
        assert len(raw) == row['clocks'] == 463888
        assert len(row['events']) == 10 and len(row['transfers']) == 57
        assert gzip.decompress((HERE/(name+'.hex.gz')).read_bytes()) == (parent/name/'out.hex').read_bytes()
        rows[name] = row
        traces.append((raw,stim))
    assert rows == json.loads((HERE/'receipt.json').read_bytes())
    a,control = traces
    assert rows['change']['transfers'] == rows['control']['transfers']
    assert rows['change']['events'] == rows['control']['events']
    assert all((x ^ y) & 0x7f8d7 == 0 for x,y in zip(a[1], control[1]))
    assert all((x ^ y) & NEIGHBORS == 0 for x,y in zip(a[0],control[0]))
    assert any((x ^ y) & 0x2800 for x,y in zip(a[0],control[0]))
    print(model, 'PASS 57 exchanges, 10 UART events, 19 neighboring bits matched across 463888 ticks')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor',type=Path,help='seven verified AD7124 driver inputs')
    parser.add_argument('--kit',type=Path)
    parser.add_argument('--out',type=Path)
    args = parser.parse_args()
    if bool(args.kit) != bool(args.out):
        parser.error('use --out and --kit together')
    run.verify(ROOT,run.PROFILE['files'])
    if args.kit:
        kit = args.kit.resolve(strict=True)
        args.out.mkdir()
        for mode in ('rtl','gate'):
            d = args.out.resolve()/mode
            d.mkdir()
            test(d,mode,kit,args.vendor)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            test(Path(tmp),'saved',None,args.vendor)
    print('Client', 'Analog Devices no-OS' if args.vendor else 'Python')


if __name__ == '__main__':
    main()
