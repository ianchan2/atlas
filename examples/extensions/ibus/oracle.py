"""Pin-only iBus/8N1 sensor checker. No assembler or lane execution model."""
def require(ok,*msg):
    if not ok:raise ValueError(*msg)

def request(spec):
    data=spec['rx']
    if (len(data)!=4 or spec['low_stop_byte'] is not None or data[0]!=4
        or data[1] not in (129,145,161) or sum(data[:2])+data[2]+256*data[3]!=65535):
        return b''
    code=data[1]
    body={129:b'',145:b'\x01\x02',161:(512+spec['sample']).to_bytes(2,'little')}[code]
    buf=bytes([len(body)+4,code])+body
    return buf+((~sum(buf))&65535).to_bytes(2,'little')

def decode(spec,enables):
    """Check all A assertions and releases, including short extraneous edges."""
    name=spec['id']
    expected=request(spec)
    actual=[k for k,x in enumerate(enables) if x!=(enables[k-1] if k else 0)]
    if not expected:
        require(not actual,name,'rejected request had output',actual[:8])
        return '-',None,0
    require(actual and not enables[-1],name,'missing start or release')
    p,q=spec['bit_ticks']
    when=actual[0]
    turn=when-spec['start']-(p*40*2+q)//(2*q)
    require(5400<=turn<=6600,name,'turnaround',turn)
    wire=[]
    for i in range(len(expected)):
        cells=[1-enables[when+((20*i+2*j+1)*3125+6)//12] for j in range(10)]
        require(cells[0]==0 and cells[9]==1,name,'framing')
        wire.append(sum(v<<k for k,v in enumerate(cells[1:9])))
    require(bytes(wire)==expected,name,'bytes',wire,expected.hex())
    require(sum(wire[:-2])+wire[-2]+256*wire[-1]==65535,name,'checksum')
    levels='1'+''.join('0'+format(v,'08b')[::-1]+'1' for v in expected)
    reference=[i*3125 for i,(a,b) in enumerate(zip(levels,levels[1:])) if a!=b]
    require(len(actual)==len(reference),name,'extra/missing edge',len(actual),len(reference))
    err=max(abs(6*(observed-when)-want) for observed,want in zip(actual,reference))
    require(err<=80*6,name,'timing',err)
    return bytes(wire).hex(),turn,round(err/6,3)

def beacon(s,observed):
    # Pin UI5 low at tick 48. The dedicated input has two stages.
    # Issue after successful poll, PAYLOAD and then the first start.
    start=52
    require(all(observed[:start]) and all(observed[start+62400:]),'beacon idle')
    for j in range(26):
        base=start+2400*j
        cells=observed[base:base+2400:240]
        require(cells[0]==0 and cells[-1]==1 and sum(v<<n for n,v in enumerate(cells[1:-1]))==s,'B byte',j)
        require(observed[base:base+2400]==b''.join(bytes([v])*240 for v in cells),'B timing',j)
