"""Delta strobe peer. c0 = tick of CS rising to close first F PUSH."""
from random import Random

SEED = 0xD371A592

def inputs(c0, stride=1700):
    """Yield (PUSH close, falling edge, width, snapshot, station label)."""
    rng = Random(SEED)
    a,b,d,e = rng.sample(range(2, 251), 4)
    values = [a,a,a,b,a,b,0,255,255,0,0,d,d,e,d,e,0,0,255,1]
    widths = [255,256,256,257,256,256,224,256,256,288,256,254,256,258,256,256,255,256,256,256]
    fixed_phase = {0:64, 1:64, 2:384, 3:384, 5:384, 6:252, 9:384, 16:253, 17:253}
    labels = {2:255, 5:0, 8:0, 10:255}
    for i,(w,v) in enumerate(zip(widths, values)):
        c = c0 + stride*i
        yield c, c+fixed_phase.get(i, rng.randint(64,384)), w, v, labels.get(i, rng.randrange(256))

def peer(c0, stride=1700):
    """Set of absolute ticks for which the peer drives UIO3 low, high otherwise."""
    lows = set()
    for c,t,w,v,_ in inputs(c0, stride):
        lows.update(range(t,t+w))
        for k,digit in enumerate(f'{v:08b}'):
            s = t+w+48+24*k
            if digit == '0':
                lows.update(range(s,s+24))
    return lows

def require(ok,reason):
    if not ok:
        raise ValueError(reason)

def _host(ui, trace, c, phase, push):
    require(ui[c-83]&4 and all(not ui[x]&4 for x in range(c-82,c)),f'CS start at {c}')
    edges = [x for x in range(c-82,c) if ui[x]&1 and not ui[x-1]&1]
    require(edges == list(range(c-75,c-6,4)),f'STB at {c}')
    din = dout = 0
    for x in edges:
        din = (din<<1) | ((ui[x]>>1)&1)
        dout = (dout<<1) | (trace[3*(x+3)]&1)
    require(trace[3*(c+3)]&1,f'ACK at {c}')
    require((din >> 10)==(5<<5 | (2 if push else 1)<<3)
            and din&1 and bin(din).count('1')%2==0,f'command at {c}')
    require(dout>>14 == phase and bin(dout).count('1')%2==0,f'reply at {c}')
    require(dout & 0x1e01 == (0x800 if push else 0xc00), f'queue grant at {c}')
    require(push or din&0x1fe==0,f'POP operand at {c}')
    return ((din if push else dout)>>1)&255

def check(ui, uio, trace, c0, stride=1700, pop=1490, phase=0):
    """One byte each input per tick. Flat trace has UO, OE, OUT in that order."""
    trials = list(inputs(c0,stride))
    end = trials[-1][0]+pop+4
    require(c0>=83 and len(ui)==len(uio)==len(trace)//3 and len(trace)==3*len(ui)
            and len(ui)>=end, 'capture length')
    closes = [x for x in range(c0-82,end) if ui[x]&4 and not ui[x-1]&4]
    require(closes==[h for c,*_ in trials for h in (c,c+pop)],'host closes')
    lows = peer(c0,stride)
    sinks = set()
    state = 0
    results = []
    counts = dict(emit=0, repeat=0, reject=0)
    for i,(_,expected_t,width,sample,tag) in enumerate(trials):
        c,p = closes[2*i:2*i+2]
        label = _host(ui,trace,c,phase,True)
        received = _host(ui,trace,p,phase^1,False)
        require(label==tag, f'label at {c}')
        t = next((x for x in range(c,p) if not uio[x]&8),p)
        r = next((x for x in range(t,p) if uio[x]&8),p)
        require((t,r-t)==(expected_t,width),f'strobe at {c}')
        value = sum(((uio[r+60+24*b]>>3)&1)<<(7-b) for b in range(8))
        require(value==sample,f'snapshot at {c}')
        category = 'reject' if r-t!=256 else 'repeat' if state==value else 'emit'
        counts[category] += 1
        if category=='emit':
            # Read the reply by sampling at cell centers, then demand every edge too.
            word = 0
            for k in range(17):
                edge = r+320+16*k
                level = 0 if trace[3*(edge+8)+1]&32 else 1
                word = 2*word+level
                if level==0:
                    sinks.update(range(edge,edge+16))
            require(word>>8==label and word&255==state^value, f'reply word at {r+320}')
            state = value
        require(received==state, f'host state at {p}')
        results.append((i,c-c0,r-c0,category,state))
    require(counts=={'emit':9,'repeat':4,'reject':7} and len(sinks)==1120,'counters')
    for x in range(c0-82,end):
        oe, data = trace[3*x+1:3*x+3]
        require((not uio[x]&8)==(x in lows), f'stimulus at {x}')
        require(not oe&8, f'input driven at {x}')
        require(bool(oe&32)==(x in sinks), f'reply OE at {x}')
        require(not (oe&data&32), f'active high at {x}')
    return dict(**counts,sink_ticks=len(sinks),jobs=results)

def negatives(ui, uio, trace, c0, stride=1700, pop=1490, phase=0):
    """Invoke only on a passing trace. Every control must fail for its intended reason."""
    check(ui,uio,trace,c0,stride,pop,phase)
    failures = {}
    t = c0+64
    p = c0+pop
    for name, reason in [('hidden sink','input driven'),('width','strobe'),
                         ('state','host state'),('false reply','reply OE'),
                         ('edge','reply OE'),('push-pull','active high')]:
        cap, ext = bytearray(trace), bytearray(uio)
        if name=='hidden sink':  # same level as peer, illicit ownership only
            cap[3*t+1] |= 8
            cap[3*t+2] &= 247
        elif name=='width':
            ext[t+255] &= 247
        elif name=='state':  # first rejection wrongly returned 1, with repaired parity
            for bit in [1,13]:
                cap[3*(p-75+4*(17-bit)+3)] ^= 1
        elif name=='false reply':
            cap[3*(t+255+320)+1] |= 32
        elif name=='edge':
            cap[3*(c0+2340)+1] &= 223
        else:
            cap[3*(c0+2340)+2] |= 32
        try:
            check(ui,ext,cap,c0,stride,pop,phase)
        except ValueError as exc:
            require(str(exc).startswith(reason),f'{name}: {exc}')
            failures[name] = str(exc)
        else:
            raise ValueError(f'missed mutation {name}')
    return failures
