"""Drive damaged UART characters, valid recodings and varied fields. Instruction model only."""
from itertools import combinations
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit('Enable Python assertions')
root = Path(__file__).resolve().parents[2]
examples = root/'examples'/'set4'
sys.path.insert(0, str(root/'breadth'))
import firmware as fw
import loopback

cases = fw.programs([examples/'fieldbus.py'])
assert len(cases) == 5

def serial(pin, period, parity):
    """Independent fixed-width reader for both raw IN stimulus and model OUT."""
    high = bytes([1])
    low = bytes([0])
    starts, chars = [], []
    t = 0
    size = (10+parity)*period
    while t < len(pin):
        if pin[t] == 1:
            t += 1
            continue
        starts.append(t)
        cells = [pin[k:k+period] for k in range(t,t+size,period)]
        assert cells[0] == low*period and cells[-1] == high*period
        assert all(c == low*period or c == high*period for c in cells)
        bits = ''.join(str(c[0]) for c in cells[1:9])
        v = int(bits[::-1],2)
        if parity:
            assert cells[9][0] == v.bit_count() % 2
        chars.append(v)
        t += size
    return bytes(chars), starts


def corrupt(raw, start, width, parity=False, bit=1):
    out = bytearray(raw)
    for j in ([bit,9] if parity else [bit]):
        for k in range(start+width*j,start+width*(j+1)):
            out[k] ^= 1
    return bytes(out)


def edges(levels):
    return [(i,v) for i,v in enumerate(levels) if v != (levels[i-1] if i else 1)]


def fail(call, reason):
    try:
        call()
    except ValueError as exc:
        assert str(exc) == reason, exc
    else:
        raise AssertionError(reason)


def transaction(i, tx, question, answer, qi, ai):
    """Check complete stimulus + response assembled independently of module data."""
    if i == 0:
        repeat = len(question) == 3
        assert question == bytes.fromhex('15 10 10' if repeat else '10 10')
        assert ai[0]+1144 <= qi[0] and qi[-1] >= ai[-1]+1144
        for j in range(1+repeat):
            assert qi[j]+1144 <= ai[j+1]
        if repeat:
            assert ai[1]+1144 <= qi[1]
        data = tx.replace(b'\x10',b'\x10\x10') + bytes.fromhex('10 03')
        check = 0
        for v in data:
            check ^= v
        assert answer == b'\x02'*(1+repeat)+data+bytes([check])
    elif i == 1:
        assert question[:5] == bytes.fromhex('53 07 07 00 01')
        assert sum(question)%256 == 0 and len(question) == 7
        assert 1560 <= ai[0]-qi[-1]-520 < 20000
        assert answer[:2] == b'\x53\x87' and sum(answer)%256 == 0
        if question[5] == 0x60:
            assert answer == bytes.fromhex('53 87 07 00 01 40 de')
        else:
            assert question[5] == 0x64
            assert answer[2:-1] == bytes([9,0,1,72,tx[0]%2,tx[0]//2])
    elif i == 2:
        assert ai[0] > qi[-1]+572
        if question == bytes.fromhex('10 7a 07 81 16'):
            payload = bytes.fromhex('08 07 01 01 03 07 64 00') + tx[:1]
        else:
            assert question == bytes.fromhex('10 7b 07 82 16')
            payload = bytes.fromhex('28 07 0b 01 01 07 65 00') + tx[1:] + bytes(2)
        n = len(payload)
        assert answer == bytes([104,n,n,104])+payload+bytes([sum(payload)%256,22])
    elif i == 3:
        assert 20000 <= ai[0]-qi[-1]-572 <= 500000
        assert question[:4] == b'\xfe'*4
        assert question[4:14] == bytes.fromhex('68 01 00 00 00 00 00 68 11 04')
        assert len(question) == 20 and sum(question[4:-2])%256 == question[-2] and question[-1] == 22
        ident = question[14:18]
        idx = [bytes.fromhex('33 34 34 35'),bytes.fromhex('33 35 34 35')].index(ident)
        payload = question[4:12]+b'\x91\x06'+ident+bytes([tx[idx]+51,86])
        assert answer == payload+bytes([sum(payload)%256,22])
    else:
        assert qi[0]+520 <= ai[0] and ai[0]+520 <= qi[1] and qi[13]+520 <= ai[1]
        assert ai[2]+520 <= qi[14] and qi[14]+520 <= ai[3] and ai[-1]+520 <= qi[-1]
        assert question[:3] == bytes.fromhex('05 0a 80') and question[3:4] == tx
        assert question[4:11] == bytes.fromhex('81 01 80 01 00 00 00')
        assert len(question) == 16 and question[-2:] == b'\x04\x06'
        assert sum(question[2:12]) == int.from_bytes(question[12:14],'big')
        assert answer[:5] == bytes.fromhex('04 06 05 0c 00') and answer[5:6] == tx
        assert answer[6:10] == bytes.fromhex('01 02 80 01')
        assert answer[10:14] == question[8:12] and answer[14:16] == b'\x01\x00'
        assert sum(answer[4:16]) == int.from_bytes(answer[16:],'big')


def audit(i, c):
    run = fw.check(c)
    assert all('LOOP ' not in c[k] for k in ('asm','listener'))
    words = [sum(not line.endswith(':') for line in c[k].splitlines()) for k in ('asm','listener')]
    print(c['name'], 'A/B words',words, 'jobs',run)
    period = 104 if i == 0 else 52
    parity = i in (0,2,3)
    m = fw.image({'A':c})[1]
    assert any(t['tx'] == u['tx'] and t['input'] != u['input'] and t['expected'] != u['expected']
               for t,u in combinations(c['trials'],2))
    for t in c['trials']:
        incoming = bytes(fw.drive(t))
        assert incoming[-1] == 1
        lines = fw.predict(c,t,m)
        assert fw.inspect(c,t,lines) == 'rejected'
        signal = lines[0]
        assert loopback.model(c,t,signal) == ['poll timeout']*3
        q, qi = serial(incoming,period,parity)
        a, ai = serial(signal,period,parity)
        transaction(i,t['tx'],q,a,qi,ai)
        print(' ', t['tx'].hex(), 'IN',q.hex(),'OUT',a.hex(),'t0',ai[0],
              'POP',t['rx'].hex(),c['listen_expect'](t).hex())
        fail(lambda:fw.predict(c, dict(t,input=[]),m),'poll timeout')
        # Drive a whole stop cell low. The lane's physical TEST must fail.
        bad = corrupt(incoming, qi[0], period, bit=9+parity)
        fail(lambda:fw.predict(c,dict(t,input=edges(bad)),m),'input test fault')
        if parity:
            bad = corrupt(incoming,qi[-1],period,bit=9)
            fail(lambda:fw.predict(c,dict(t,input=edges(bad)),m),'input test fault')
        # Invert a complete input data bit, repairing character parity.
        k = [0,-1,-2,-2,13][i]
        altered = corrupt(incoming,qi[k],period,parity)
        assert serial(altered,period,parity)[0][k] == q[k]^1
        neg = dict(t,input=edges(altered),rx=b'\xff'*len(t['tx']))
        neg_out = fw.predict(c,neg,m)[0]
        assert serial(neg_out,period,parity)[0] == [b'\x02',b'',b'',b'',b'\x04\x15'][i]
        # Corrupt a check byte on OUT, preserving valid character framing.
        k = [-1,-1,-2,-2,-1][i]
        altered = corrupt(signal,ai[k],period,parity)
        assert serial(altered,period,parity)[0][k] == a[k]^1
        try:
            c['decode'](altered,None,None)
        except ValueError:
            pass
        else:
            raise AssertionError('undetected output check-byte change')
        try:
            loopback.model(c,t,altered)
        except ValueError as exc:
            reason = exc.args[0]
            assert isinstance(reason,tuple) and reason[0] == 'result', reason
            expected_b = c['listen_expect'](t)
            if i in (1,4):
                assert reason[1][-1] == 255
            else:
                assert reason[1][-1] == expected_b[-1]^1
        else:
            raise AssertionError('undetected B mutation')


for i,c in enumerate(cases):
    audit(i,c)
print('PASS 21 each: transactions, output sample flips, legal-UART check-byte changes on OUT, B result changes, silent peers, bad stop, invalid peer data with repaired parity')
print('PASS 12 incoming parity errors, 63 positive receiver offsets, 63 absent listener inputs')


def sweep(i,c):
    """Sparse cross-products where exhaustive pairs would not be light."""
    mem = fw.image({'A':c})[1]
    width = len(c['listen_expect'](c['trials'][0]))
    b = dict(asm=c['listener'],trials=[dict(tx=bytes(width))])
    monitor = fw.image({'A':b})[1]
    n = 0

    def test(t,payload,got,decoded,obs,events=None):
        nonlocal n
        job = dict(t,tx=bytes(payload),rx=bytes(got))
        if events is not None:
            job.update(input=events)
        out = fw.predict(c,job,mem)
        assert c['decode'](*out) == bytes(decoded)
        offset = 96
        follow = dict(tx=bytes(width),rx=bytes(obs),ticks=offset+job['ticks']+20,
                      input=[(k+offset,v) for k,v in edges(out[0])])
        fw.predict(b,follow,monitor)
        n += 1

    t = c['trials']
    if i == 0:
        for v in range(256):
            pair = [v,(v+17)%256]
            x = 0x13
            for item in pair:
                if item != 16:
                    x ^= item
            retry = v % 2
            test(t[2*retry],pair,[21 if retry else 16,16],[1+retry]+pair,pair+[x])
    if i == 1:
        for flags in range(4):
            test(t[0],[flags],[96],[64],[64,222])
            test(t[1],[flags],[100],[72,flags&1,flags>>1],[72,212-flags.bit_count()])
    if i == 2:
        for v in range(256):
            if not v & 14:
                k = (v+127)%256
                test(t[0],[v,0],[122,k],[1,v],[1,v,k])
            k = (v+168)%256
            test(t[1],[0,v],[123,k],[11,v],[11,v,k])
    if i == 3:
        for v in range(100):
            bcd = int(str(v),16)
            for phase in (1,2):
                pair = [0,0]
                pair[phase-1] = bcd
                k = (192+phase+bcd)%256
                test(t[phase-1],pair,[phase,k],[phase,bcd,35],[phase,bcd,k])
    if i == 4:
        for dev in (1,2):
            for tag in range(64):
                raw = bytearray(fw.drive(t[2*(dev-1)]))
                # Independently replace last system byte and low checksum.
                for pos,v in ((10,tag),(12,131+dev+tag)):
                    at = 1800+520*pos
                    for j in range(8):
                        k = at+52*(j+1)
                        raw[k:k+52] = bytes([(v>>j)&1])*52
                test(t[0],[dev],[tag],[dev,tag],[dev,tag,1],edges(raw))
    print('PASS sweep',n,c['name'])
    return n


assert sum(sweep(i,c) for i,c in enumerate(cases)) == 880
print('PASS 880 additional software model iterations on A and B at +96 ticks')

c = cases[3]
m = fw.image({'A':c})[1]
invalid = 0
for phase in (0,1):
    for x in range(256):
        if x//16 < 10 and x%16 < 10:
            continue
        pair = bytearray(2)
        pair[phase] = x
        neg = dict(c['trials'][phase],tx=bytes(pair),rx=bytes([2 if phase else 255,255]))
        pin = fw.predict(c,neg,m)[0]
        assert all(pin)
        invalid += 1
assert invalid == 312
print('PASS all 312 selected non-BCD bytes, two phases, A silent')
