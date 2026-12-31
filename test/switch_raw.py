"""Decode the fixed switch capture from raw pins with no shared observer or call log."""
from pathlib import Path
from binascii import crc_hqx
from hashlib import sha256
import gzip
import json
import subprocess
import sys
import tempfile

if not __debug__:
    raise SystemExit('Enable Python assertions')
case = Path(__file__).resolve().parents[1]/'examples/extensions/switch'
proof = json.loads((case/'capture/receipt.json').read_bytes())
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)/'input'
    subprocess.run([sys.executable, '-IB', case/'case.py', 'make', folder], check=True)
    blobs = {file.name:file.read_bytes() for file in folder.iterdir()}
assert {k:sha256(v).hexdigest() for k,v in blobs.items()} == proof['inputs']
stim = blobs['stim.txt']
raw = gzip.decompress((case/'capture/pins.hex.gz').read_bytes())
assert sha256(raw).hexdigest() == proof['capture']['rtl'] == proof['capture']['gate']
print("stim, output", sha256(stim).hexdigest(), sha256(raw).hexdigest())
x = []
for line in stim.splitlines():
    count, word = line.split()
    x += [int(word, 16)] * int(count)
y = [int(line, 16) for line in raw.splitlines()]
assert len(x) == len(y) == 568544
assert all(a >> 16 == 7 for a in x[12:-12])
assert all(not (~a & (b >> 8) & 255) for a, b in zip(x, y))
io = [a & (~(b >> 8) | b) & 255 for a, b in zip(x, y)]

def edges(arr, bit, r, level):
    return [i for i in r if ((arr[i]^arr[i-1]) >> bit) & 1 and (arr[i] >> bit) & 1 == level]

def sample(arr, bit, indices, delay=0):
    return ''.join(str(arr[i+delay] >> bit & 1) for i in indices)

def number(arr, bit, indices, delay=0):
    return int(sample(arr, bit, indices, delay), 2)

def host(t):
    assert x[t-1] & 1024 and not x[t] & 1024
    c = t
    while not x[c] & 1024:
        c += 1
    rises = edges(x, 8, range(t,c), 1)
    assert rises == list(range(t+7,c-4,4))
    return c+3, sample(x,9,rises), sample(y,16,rises,3), y[c+3]>>16 & 1

def verify_load(t, image, marker, key, bad):
    close, din, dout, ack = host(t)
    assert din.startswith(marker)
    width = 8 * len(image)
    prog = format(int.from_bytes(image,'big'), '0%db' % width)
    complement = prog.translate(str.maketrans("01","10"))
    tag = crc_hqx(image,0xffff)^key^bad
    assert din == marker + prog + complement + format(tag,'016b')
    assert dout[len(marker)+width:-16] == prog
    assert ack == 1-bad
    print("load",t,len(din),"tag",hex(tag),"ACK",close,ack)
    return close

assert verify_load(28,blobs['image.bin'],'',0x5ad0,0) == 197097
N = 32928
groups = [2<<16,0xc000,128<<16,32<<16,0x2828]
for quiet,busy,cmd,decision,diag,expected in [
        (225412,259588,259588,292505,293092,1),
        (321684,355860,355860,388777,389364,49),
        (473220,507396,523873,523958,540900,1)]:
    r = range(busy,busy+N)
    assert all((v & 0x700)==0x400 for v in x[quiet:quiet+N])
    assert all(not ((x[quiet+j]^x[busy+j]) & ~0x700) for j in range(N))
    assert all(not ((y[quiet+j]^y[busy+j]) & 0xfeffff) for j in range(N))
    assert edges(x,10,r,0)==[cmd] and edges(x,10,r,1)==[decision-3]
    if cmd == busy:
        assert verify_load(cmd,blobs['B.bin'],format(0x39b43,'018b'),
                           0x5ab1,int(cmd==259588)) == decision
    else:
        close, din, dout, ack = host(cmd)
        assert (close,int(din,2),ack)==(decision,0x39f63,1)
    _, qdin, _, qack = host(diag)
    _, rdin, rout, rack = host(diag+96)
    assert (int(qdin,2), qack,int(rdin,2),rack,int(rout,2)&0x1fff)==(0x39fa3,1,0x8001,1,expected)
    delta = lambda i: y[i]^y[i-1]
    counts = [sum(bool(delta(i)&g) for i in r) for g in groups]
    simultaneous = [i for i in r if all(delta(i)&g for g in groups)]
    assert simultaneous==([decision] if cmd!=busy else [])
    assert counts == [6,52,6,14,140]
    print("window",quiet,busy,"host differences",sum(y[i]!=y[i-busy+quiet] for i in r),
          "peer raw transitions", counts,"all five",simultaneous,
          "diagnostic",hex(expected))
    # Recover peer words directly from the resolved pin levels.
    spi = [i for i in edges(x,12,r,1) if not x[i]&0x800]
    assert len(spi)==16 and (number(io,0,spi),number(y,17,spi))==(0x7600,0xff45)
    scl = edges(io,6,r,1)
    assert len(scl)==19 and sample(io,7,scl)== '10100100'+'0'+'00111001'+'0'+'0'
    assert all(not ((x[i]|y[i]>>8)&128) for i in [scl[8],scl[17]])
    phase = edges(x,14,r,0)
    assert len(phase)==8 and number(io,2,phase)==number(y,23,phase,7)==0xa5
    start = edges(y,21,r,0)[0]
    man = sample(y,21,range(start+90,start+2880,180))
    assert man==''.join('10' if b=='1' else '01' for b in '01000011')
    mdc = edges(io,3,r,1)
    assert sample(io,5,mdc)=='1'*32+'0110000010001010'+format(0xbeef,'016b')
    assert not any(y[i]&0x2000 for i in mdc[-17:])
    assert all(not y[i]&4096 for i in r)

# Compare every tick of every B drive pulse and all incoming B lows.
def low_runs(arr,bit,low):
    s = range(197098,len(x)-12)
    return list(zip(edges(arr,bit,s,low),edges(arr,bit,s,1-low),strict=True))

def cells(t,word,one,zero,period):
    return [(t+i*period,t+i*period+(one if b=='1' else zero)) for i,b in enumerate(word)]

def uart(t,v):
    word = '0'+format(v,'08b')[::-1]+'1'
    return [(t+180*i,t+180*j) for i in range(10) if word[i]=='0' and word[i-1]=='1'
            for j in [word.index('1',i)]]

requests = [212360,308632,556440]
assert low_runs(x,13,0)==sum((uart(t,0x69) for t in requests),[])
assert low_runs(x,4,0)==sum((cells(t,format(v,'08b')+'1',112,338,450)
                              for t,v in [(401313,1),(427936,0),(457574,0)]),[])
answers = [(431989,0x090023),(461627,0x090003)]
replies = sum((uart(t+1982,0x96) for t in requests),[])
for t,v in answers:
    replies += cells(t,format(v,'024b')+'1',90,270,360)
assert all(not (v&4096 and v&16) for v in y)
assert low_runs(y,12,1)==sorted(replies)
assert not y[-13]&4096 and not y[197097]&4096
_,din,dout,ack=host(416420)
assert (int(din,2),int(dout,2)&0x1fff,ack)==(0xa201,0x604,1)
print("Three 69->96 UART, 01 silent + fault 2, two ID replies verified",answers)
