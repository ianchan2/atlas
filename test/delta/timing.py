"""Manual-derived ISA sanity check, no access to the device or test vectors."""
from pathlib import Path
import atlas_asm

source = ''.join(f'.lane {i}\nHALT\n' for i in 'ABCDE') + Path('F.asm').read_text()
bank = atlas_asm.assemble(source)[-512:]
prog = [atlas_asm.decode(int.from_bytes(bank[i:i+2], 'big')) for i in range(0,512,2)
        if bank[i:i+2] != b'\xff\xff']

def check(gap, width, label, old, snapshot):
    # c=0. START chosen for this check, all output predictions are independent
    # of START as long as the first WAIT has already begun and does not expire.
    start = 4
    rise = gap + width
    tick = start + 2
    pc = tx = rx = x = stamp = count = 0
    events = []
    samples = []
    stored = old
    for _ in range(100):
        op, *a = prog[pc]
        pc += 1
        cost = 1
        if op == 'WAIT':
            pin, level, blocks = a
            match = (rise if level else gap) + 3
            assert pin == 3 and tick <= match < tick + blocks*64
            if level:
                assert tick >= gap + 3
            cost = match+1-tick
        elif op == 'STAMP':
            stamp = tick-start-1
        elif op == 'X_TLO':
            x = stamp & 255
        elif op == 'PLOAD':
            assert a == [0]
            x = stored
        elif op == 'RX_X':
            rx = x
        elif op == 'X_RX':
            x = rx
        elif op == 'X_XOR_RX':
            x ^= rx
        elif op == 'JXZ':
            if x == 0:
                pc = a[0]
                cost = 2
        elif op == 'DELAY':
            cost = a[0]
        elif op == 'LOOP':
            count += 1
            if count < a[0]:
                pc = a[1]
                cost = 2
            else:
                count = 0
        elif op == 'TAKE':
            pin, order, cost = a
            assert (pin,order) == (3,0)
            at = tick - 3 - rise
            samples.append(at)
            idx = (at - 48) // 24
            assert 0 <= idx < 8
            rx = ((rx << 1) & 255) | ((snapshot >> (7-idx)) & 1)
        elif op == 'PAYLOAD':
            tx = label
        elif op == 'TX_X':
            tx = x
        elif op == 'PIN':
            pin, level, cost = a
            assert pin == 4
            events.append((tick-rise, level))
        elif op == 'SEND':
            pin, order, cost = a
            assert (pin,order) == (4,0)
            events.append((tick-rise,tx >> 7))
            tx = (tx << 1) & 255
        elif op in ('HALT','PSTORE'):
            if op == 'PSTORE':
                assert a == [0]
                stored = x
            break
        else:
            raise AssertionError(op)
        tick += cost
    else:
        raise AssertionError('no terminal')

    new = snapshot if width == 256 else old
    assert rx == stored == new
    assert samples == (list(range(60,240,24)) if width == 256 else [])
    if old != new:
        bits = f'0{label:08b}{old^new:08b}'
        assert events == [(320+16*i,int(b)) for i,b in enumerate(bits)]
        assert tick == rise+592
    else:
        assert events == []
        assert tick == rise+(258 if width == 256 else 10)

for gap in range(64,385):
    for width in range(224,289):
        check(gap,width,gap%256,0xA5,0x5A)
print('All 20,865 gap/width pairs at one prior and new snapshot')
for old in range(256):
    for snapshot in range(256):
        check(64,256,(old+snapshot)%256,old,snapshot)
print('All 65,536 prior/new snapshot pairs at one valid arrival, varying label')
