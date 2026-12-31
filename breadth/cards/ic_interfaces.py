"""Peripheral exercises. The input schedules are digital fixtures."""
from itertools import groupby

CASES=[]

def need(ok,reason):
    if not ok:
        raise ValueError(reason)

def spans(line,target):
    i=0
    windows=[]
    for level,g in groupby(line):
        end=i+sum(1 for _ in g)
        if level==target:
            windows.append((i,end))
        i=end
    return windows

def add(name,family,clock,url,scope,code,decoder,trials,wide=False):
    CASES.append(dict(name=name,family=family,clock=clock,url=url,scope=scope,
                      asm='\n'.join(code),decode=decoder,trials=trials,wide=wide))

def point(ticks,tx,answer,damage,rx=None,stim=None):
    t=dict(tx=tx,expected=answer,ticks=ticks,damage=damage)
    if rx is not None:
        t['rx']=rx
    if stim is not None:
        t['input']=stim
    return t

def stamps(edges):
    return b''.join((i+4).to_bytes(2,'little') for i in edges)


def thermo():
    # A timing mark one tick after each save. The example takes one cycle.
    read=['X_TLO','RX_X','NEXT','X_THI','RX_X']
    return (['WAIT IN LOW 32','WAIT IN HIGH 32','STAMP','PIN OUT LOW 1']
        +read+['NEXT','WAIT IN LOW 200','STAMP','PIN OUT HIGH 1']
        +read+['NEXT','DELAY 4096','DELAY 4096','TEST IN LOW 1',
               'WAIT IN HIGH 256','STAMP','PIN OUT LOW 16','PIN OUT HIGH 1']+read+['HALT'])

def heat(a,b):
    rising=50
    falling=rising+a
    next_cycle=falling+b
    return point(37000,bytes(6),a.to_bytes(2,'big')+b.to_bytes(2,'big'),
        ('out',82),stamps([rising,falling,next_cycle]),
        [(10,0),(rising,1),(falling,0),(next_cycle,1)])

def read_thermo(out,clk,aux):
    z=spans(out,0)
    need(len(z)==2 and z[1][1]-z[1][0]==16,'measurement and terminal marker')
    a=z[0][1]-z[0][0]
    b=z[1][0]-z[0][1]
    need(8000<=a<=12000 and 9000<=b<=24000,'reference pulse')
    need(-40<=235-400*a/b<=100,'temperature in demonstration range')
    return a.to_bytes(2,'big')+b.to_bytes(2,'big')

add('TMP04 ratiometric temperature','Pulse intervals',1,
    'https://www.analog.com/media/en/technical-documentation/data-sheets/tmp03_04.pdf',
    'At 1 MHz three IN edges produce six timestamp bytes and a delayed OUT timing copy with a 16-clock end marker for one whole sensor period, assuming T1 fits 12 ms and T2 lies between 9 and 24 ms with host-side conversion.',
    thermo(),read_thermo,[heat(10000,16000),heat(9500,19000),heat(10500,17500)])


def ranging():
    save=['STAMP','X_TLO','RX_X','NEXT','X_THI','RX_X']
    # Match the command start in both paths. Duration chooses the preset.
    return (['X_PAYLOAD','JXZ short','DELAY 1','PIN OUT LOW 100',
             'DELAY 908','JMP listen','short:','PIN OUT LOW 100',
             'DELAY 300','listen:','PIN OUT HIGH 1','WAIT IN HIGH 1','WAIT IN LOW 8']
        +save+['NEXT','WAIT IN HIGH 8']+save
        +['NEXT','WAIT IN LOW 64']+save
        +['NEXT','WAIT IN HIGH 8']+save+['DELAY 4000','HALT'])

def ping(preset,delay,width):
    end=3+{1:400,2:1010}[preset]
    burst=end+100
    echo=burst+200+delay
    events=[burst,burst+200,echo,echo+width]
    return point(9000,bytes([preset-1])+bytes(7),bytes([preset]),('out',101),
        stamps(events),[(3,0),(end,1)]+list(zip(events,[0,1,0,1])))

def read_ping(out,clk,aux):
    z=spans(out,0)
    need(len(z)==1 and z[0][0]>=2 and len(out)-z[0][1]>=4000,'TCI framing')
    width=z[0][1]-z[0][0]
    need(328<=width<=472 or 920<=width<=1100,'burst command duration')
    return bytes([1 if width<500 else 2])

add('PGA460 time-command ranging','Timed half-duplex',1,
    'https://www.ti.com/lit/ds/symlink/pga460.pdf#page=25',
    'OUT requests either burst preset at 1 MHz through an open-drain adapter and IN waits for release before timing both edges of the scheduled burst and one echo, assuming healthy status and excluding acoustic ranging.',
    ranging(),read_ping,[ping(1,630,200),ping(1,1670,124),ping(2,2200,74)])


def scan():
    # Observe the active-low SDO word. CLK is a second, active-high key monitor.
    return ['WAIT IN LOW 64','WAIT IN HIGH 4','DELAY 18','CALL bank',
            'NEXT','CALL bank','DELAY 2100','HALT',
            'bank:','PIN OUT LOW 8','TAKE IN MSB 1','J1 up',
            'PIN CLK HIGH 1','JMP done','up:','PIN CLK LOW 2',
            'done:','PIN OUT HIGH 10','PIN CLK LOW 15','LOOP 8 bank','RET']

def keys(mask,arrival):
    ready=arrival+93
    first=ready+23
    stim=[(arrival,0),(ready,1)]
    prev=1
    for n in range(16):
        select=first+40*n+4*(n//8)
        v=1-((mask>>n)&1)
        if v!=prev:
            stim.append((select+1,v))
            prev=v
    if not prev:
        stim.append((select+20,1))
    return point(3550,bytes(2),mask.to_bytes(2,'little'),('out',first+1),
                 bytes(int(f'{x:08b}'[::-1],2) for x in (mask^65535).to_bytes(2,'little')),stim)

def read_keys(out,clk,aux):
    lows=spans(out,0)
    need(len(lows)==16 and lows[0][0]>=103,'16-key scan')
    need(len(out)-lows[-1][1]>2000 and not any(aux),'return to standby')
    mask=0
    need(not any(clk[:lows[0][0]]),'initial marker')
    for i,(a,b) in enumerate(lows):
        need(b-a==13 and a-lows[0][0]==40*i+4*(i//8),'SCL timing')
        marker=spans(clk[a:a+40],1)
        if marker:
            need(marker==[(10,23)],'key marker')
            mask|=1<<i
    need(not any(clk[lows[7][0]+40:lows[8][0]]) and not any(clk[lows[-1][0]+40:]),'end marker')
    return mask.to_bytes(2,'little')

add('TTP229-BSF key scan','Key scanner',1,
    'https://hubtronics.in/docs/TTP229-BSF.pdf#page=8',
    'A 1 MHz lane waits for active-low DV on IN, scans 16 SDO bits over OUT at 25 kHz with a four-clock byte gap and marks pressed keys on CLK with the multi-key option enabled and a scripted peer.',
    scan(),read_keys,[keys(0x8011,33),keys(0x4290,284)],True)


def converters():
    # CLK is inverted SCLK. AUX makes data observable at each falling SCLK edge.
    p=['DELAY 4','PIN OUT LOW 4','CALL octet']
    p+=['NEXT','CALL octet']*7
    p+=['PIN OUT HIGH 5','PIN AUX LOW 16','HALT',
        'octet:','TAKE IN MSB 1','J1 one','PIN AUX LOW 1','JMP strobe',
        'one:','PIN AUX HIGH 2','strobe:','PIN CLK HIGH 8','PIN CLK LOW 4',
        'LOOP 8 octet','RET']
    return p

def channels(data):
    first=4
    when=first+1
    inp=[]
    prev=1
    for i in range(64):
        bit=data[i//8]>>(7-i%8)&1
        if bit!=prev:
            inp.append((when,bit))
            prev=bit
        if not i:when=first+20
        else:when+=23 if i%8==0 else 19
    if not prev:inp.append((1256,1))
    return point(1330,bytes(8),data,('clk',18),data,inp)

def read_adc(out,clk,aux):
    cs=spans(out,0)
    edges=spans(clk,1)
    need(len(cs)==1 and len(edges)==64,'one conversion group')
    start,end=cs[0]
    need(edges[0][0]-start==11 and end-edges[-1][1]==7,'CS guards')
    word=0
    for i,(a,b) in enumerate(edges):
        need(b-a==8,'SCLK low')
        if i:
            need(a-edges[i-1][1]==(15 if i%8==0 else 11),'SCLK high')
        need(len(set(aux[a-2:b]))==1,'unstable copied data')
        word=word*2+aux[a]
    need(not any(aux[:start]) and not any(aux[end+5:]),'guard idle')
    return word.to_bytes(8,'big')

add('AD7606-4 four-channel read','Serial acquisition',10,
    'https://www.analog.com/media/en/technical-documentation/data-sheets/ad7606_7606-6_7606-4.pdf#page=29',
    'After conversion the 10 MHz lane holds OUT as CS across all 64 DOUTA bits on IN, reads V1 through V4 with inverted SCLK on CLK and mirrors data on AUX, assuming BUSY has cleared externally.',
    converters(),read_adc,[channels(bytes.fromhex(s)) for s in
        ('8000ffff00007fff','3c420001aaaaf09d')],True)


def panel():
    # 4 control bytes, 3 grayscale words from the queue, 9 dark outputs.
    # Ret + payload fetch + call take the place of six clocks of low time.
    p=[]
    for i,value in enumerate((0x96,0xdf,0xff,0xff)):
        if i:
            p.append('DELAY 1')
        p+=[f'BYTE {value}','CALL byte_out']
    for i in range(6):
        p+=['NEXT' if i else 'DELAY 1','PAYLOAD','CALL byte_out']
    p+=['DELAY 4','PIN OUT LOW 4','dark:']
    p+=['PIN CLK HIGH 5','PIN CLK LOW 11']*8
    p+=['PIN CLK HIGH 5','PIN CLK LOW 9','LOOP 16 dark','DELAY 256','HALT']
    p+=['byte_out:','SEND OUT MSB 4','PIN CLK HIGH 5','PIN CLK LOW 5',
        'LOOP 7 byte_out','DELAY 1','SEND OUT MSB 4','PIN CLK HIGH 5',
        'PIN CLK LOW 1','RET']
    return p

def read_panel(out,clk,aux):
    edges=spans(clk,1)
    need(len(edges)==224 and not any(aux),'one complete packet')
    word=0
    for i,(a,b) in enumerate(edges):
        need(b-a==5 and a-edges[0][0]==i*16,'regular SCKI')
        need(a>=4 and len(set(out[a-4:b+1]))==1,'SDTI setup and hold')
        word=2*word+out[a]
    need(len(out)-edges[-1][0]>=128,'internal latch gap')
    need(word>>218==0x25,'write')
    need((word>>213)&31==22,'grouped rising edge, internal PWM, reset, repeat, unblank')
    need(all(((word>>n)&127)==127 for n in (192,199,206)),'brightness')
    need(word&((1<<144)-1)==0,'lower nine channels dark')
    return ((word>>144)&((1<<48)-1)).to_bytes(6,'big')

add('TLC59711 timed latch','Display packet',16,
    'https://www.ti.com/lit/ds/symlink/tlc59711.pdf#page=27',
    'At 16 MHz OUT and CLK send one 224-bit internal-clock command with three live 16-bit grayscale channels and nine dark channels at 1 MHz SCKI, followed by the latch gap without measuring PWM.',
    panel(),read_panel,[point(3950,v,v,('clk',14)) for v in
                        (bytes.fromhex('00018000ffff'),bytes.fromhex('9abcee031309'))],True)


def flex():
    char=['PIN OUT LOW 24']+['SEND OUT LSB 24']*8
    p=['LDX 49','POLY_HI_X','LDX 255','CRC_HI_X','BYTE 85','CALL raw']
    p+=['DELAY 17','LDX 224','TX_X','CALL field',
        'DELAY 4','LDX 0','TX_X','CALL field','DELAY 4']
    p+=['data:','X_PAYLOAD','TX_X','CALL field','JLAST sum','NEXT','JMP data',
        'sum:','DELAY 2','X_CRC_HI','TX_X','CALL raw','DELAY 45','HALT']
    p+=['raw:']+char+['PIN OUT HIGH 1','RET']
    return p+['field:']+char+['PIN OUT HIGH 6']+[f'CRCP {i}' for i in range(8)]+['RET']

def flex_crc(body):
    remainder=255
    for c in body:
        for _ in range(8):
            bit=(remainder>>7)^(c&1)
            remainder=(remainder<<1)&255
            if bit:remainder^=49
            c>>=1
    return remainder

def read_flex(out,clk,aux):
    start=out.find(b'\0')
    need(start>0 and len(out)>=start+1920,'whole frame')
    word=[]
    for i in range(8):
        bits=[]
        for j in range(10):
            a=start+(i*10+j)*24
            need(len(set(out[a:a+24]))==1,'unstable symbol')
            bits.append(out[a])
        need(not bits[0] and bits[-1],'8N1')
        word.append(sum(b<<k for k,b in enumerate(bits[1:9])))
    need(all(out[start+1920:]),'trailing idle')
    need(word[:3]==[0x55,0xe0,0x00],'broadcast four-byte write to IOUT0')
    need(max(word[3:7])<=63,'reserved bits')
    need(flex_crc(word[1:7])==word[7],'frame check')
    return bytes(word[3:7])

add('TPS929120-Q1 FlexWire burst','Asynchronous control',12,
    'https://www.ti.com/lit/ds/symlink/tps929120-q1.pdf#page=39',
    'A 12 MHz lane sends a 500 kbaud broadcast write to IOUT0 through IOUT3 on OUT, accumulating the FlexWire checksum in stop bits with CRCP, with no reply or LED load simulated.',
    flex(),read_flex,[point(2020,v,v,('out',29)) for v in
                      (bytes.fromhex('02040517'),bytes.fromhex('2319003f'))])
