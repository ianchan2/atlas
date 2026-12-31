"""Timing and framing at digital boundaries for video and audio.

In the three 625-line examples, IN supplies a line cue, OUT marks the
recovered horizontal reference and CLK carries binary insertion data.
No signal levels, analog filters or physical display behavior are implied.
"""
CASES = []


def case(name, family, clock, url, scope, code, reader, *tests, wide=True):
    CASES.append(dict(name=name,family=family,clock=clock,url=url,scope=scope,
                      asm='\n'.join(code+['HALT']),decode=reader,trials=list(tests),wide=wide))


def trial(tx, ticks, damage, result=None, **kw):
    return dict(tx=bytes.fromhex(tx),ticks=ticks,damage=damage,
                expected=bytes.fromhex(result or tx),**kw)


def need(ok, error):
    if not ok:
        raise ValueError(error)


def edges(pin):
    return [i for i in range(1,len(pin)) if pin[i]!=pin[i-1]]


def stable(pin,a,n):
    need(0<=a<a+n<=len(pin) and pin.count(pin[a],a,a+n)==n, 'glitch or short trace')
    return pin[a]


def uint(bits):
    value = 0
    for bit in bits:
        value = 2*value+bit
    return value


def cells(pin,k,n,period):
    return [stable(pin,k+i*period,period) for i in range(n)]


def octets(bits,lsb=False):
    need(len(bits)%8==0, 'partial octet')
    return bytes(uint(bits[i:i+8][::-1] if lsb else bits[i:i+8]) for i in range(0,len(bits),8))


def start(out,clock):
    e = edges(out)
    need(len(e)==2 and out[0] and e[1]-e[0]==round(clock*4.7), 'line sync')
    return e[0]


def biphase(levels):
    need(all(a!=b for a,b in zip(levels[::2],levels[1::2])), 'biphase midpoint')
    return levels[::2]


def wss():
    lines = ['WAIT IN LOW 4','PIN OUT LOW 94','PIN OUT HIGH 126']
    for v in f'{0x1f1c71c7:029b}{0x1e3c1f:024b}':
        lines.append('PIN CLK '+('HIGH' if int(v) else 'LOW')+' 4')
    lines[-1] = 'PIN CLK HIGH 2'
    lines += ['X_PAYLOAD']
    for i in range(14):
        if i==8:
            lines += ['NEXT','X_PAYLOAD']
        half = 9 if i==7 else 12 if i==13 else 11
        lines += [f'MANCHESTER {i%8}','SEND CLK MSB 12',f'SEND CLK MSB {half}']
    return lines


def read_wss(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    k = start(out,20)+220
    chips = cells(clk,k,137,4)
    need(not any(clk[:k]+clk[k+548:]), 'line 23 gate')
    need(uint(chips[:29])==0x1f1c71c7 and uint(chips[29:53])==0x1e3c1f,'run-in or start')
    bits = []
    for i in range(53,137,6):
        a,b = chips[i],chips[i+3]
        need(a!=b and chips[i:i+6]==[a]*3+[b]*3, 'six-chip symbol')
        bits.append(a)
    need(sum(bits[:4])%2==1 and not bits[7], 'aspect parity or reserved bit')
    return octets(bits+[0,0],True)


case('625-line WSS aspect signalling','Broadcast metadata',20,
     'https://www.etsi.org/deliver/etsi_i_ets/300200_300299/300294/03_20_114/ets_300294e03c.pdf#page=11',
     'At 11 µs from OUT sync, CLK emits the 29-chip run-in, 24-chip start and 14 wide-screen bits with aspect parity on a simulated line 23, omitting the PAL carrier.',
     wss(),read_wss,trial('08 00',940,('clk',290),input=[(32,0),(126,1)],rx=b'\1\1'),
     trial('07 01',940,('clk',692),input=[(94,0),(188,1)],rx=b'\1\1'))


def vps():
    lines = ['JMP main','byte:']
    for i in range(8):
        lines += [f'MANCHESTER {i}','SEND CLK MSB 8',f'SEND CLK MSB {1 if i==7 else 7}']
    lines += ['RET','main:','WAIT IN LOW 4','PIN OUT LOW 188','PIN OUT HIGH 256','DELAY 56']
    # The second pair of the start code intentionally violates biphase.
    for bit in '10'*8+'1000101010011001':
        lines.append('PIN CLK '+('HIGH' if int(bit) else 'LOW')+' 8')
    lines[-1]='PIN CLK HIGH 3'
    for i in range(13):
        lines += ['NEXT' if i>8 else 'DELAY 1','LDX 0' if i<8 else 'X_PAYLOAD','CALL byte']
    return lines + ['DELAY 5']


def read_vps(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    k = start(out,40)+500
    chips = cells(clk,k,240,8)
    need(not any(clk[:k]+clk[k+1920:]), 'line 16 gate')
    need(uint(chips[:32])==0xaaaa8a99, 'VPS start violation')
    data = octets(biphase(chips[32:]),True)
    need(data[:8]==bytes(8),'fixed service bytes')
    return data[8:]


case('VPS dedicated data line','Broadcast metadata',40,
     'https://www.etsi.org/deliver/etsi_i_ets/300200_300299/300231/01_60/ets_300231e01p.pdf#page=36',
     'CLK inserts the 48 µs run-in, illegal biphase delimiter and 13 service octets at 2.5 Mbit/s after OUT sync, with synthetic final fields and no programme scheduling semantics.',
     vps(),read_vps,trial('10 34 27 45 09',2700,('clk',697),input=[(40,0),(228,1)],rx=b'\1'*5),
     trial('1c 95 10 67 28',2700,('clk',2045),input=[(106,0),(294,1)],rx=b'\1'*5))


def teletext():
    # Three bit times span exactly 32 ticks at 74 MHz. A loop emits the last
    # 36 space characters. Each byte carries its own parity or address code.
    lines = ['WAIT IN LOW 4','PIN OUT LOW 256','DELAY 92','PIN OUT HIGH 255','DELAY 151']
    for byte in range(12):
        if byte==9:
            lines.append('padding:')
        if byte<3 or byte>=9:
            lines += [f'BYTE {0x55 if byte<2 else 0x27 if byte==2 else 0x20}']
        else:
            if byte>3:
                lines.append('NEXT')
            lines.append('PAYLOAD')
        for i in range(8):
            n = (11,10,11)[(8*byte+i)%3]
            if i==7:
                n -= 3 if byte==11 else 2 if 3<=byte<8 else 1
            lines.append(f'SEND CLK LSB {n}')
    return lines + ['LOOP 12 padding','DELAY 2']


def read_text(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    k = start(out,74)+755
    need(not any(clk[:k]+clk[k+3840:]), 'line data gate')
    boundaries = [(i*32+1)//3 for i in range(361)]
    bits = [stable(clk,k+a,b-a) for a,b in zip(boundaries,boundaries[1:])]
    need(uint(bits[:24])==0xaaaae4, 'clock run-in or frame byte')
    for j in (24,32):
        p,a,q,b,r,c,t,d = bits[j:j+8]
        need((p^a^c^d) and (q^a^b^d) and (r^a^b^c) and (p^a^q^b^r^c^t^d),
             'Hamming address')
    address = uint(bits[25:40:2][::-1])
    need(1<=address>>3<=23, 'text row')
    data = octets(bits[40:],True)
    need(all(bin(v).count("1")%2 for v in data) and data[4:]==b' '*36, 'parity or row fill')
    return bytes([address])+bytes(v&127 for v in data[:4])


case('System B Teletext row','Broadcast metadata',74,
     'https://www.etsi.org/deliver/etsi_en/300700_300799/300706/01.02.01_40/en_300706v010201o.pdf#page=15',
     'CLK carries all 45 bytes with coded address, four text bytes and 36 spaces at an average 6.9375 Mbit/s after OUT sync, with rounded bit edges and no pulse-shaping claim.',
     teletext(),read_text,trial('c7 15 54 45 d3 54',4900,('clk',820),'09 54 45 53 54',input=[(40,0),(388,1)]),
     trial('49 02 4c 49 ce 45',4900,('clk',1860),'12 4c 49 4e 45',input=[(92,0),(440,1)]))


def ntsc():
    # One 4004-clock line at 63 MHz. The active segment has eight bars.
    lines = ['DELAY 25','PIN OUT LOW 256','DELAY 40','PIN OUT HIGH 256','DELAY 39','PAYLOAD']
    for _ in range(8):
        lines += ['SEND CLK MSB 256','DELAY 159']
    return lines + ['PIN CLK LOW 92','PIN OUT LOW 256','DELAY 40','PIN OUT HIGH 96']


def read_ntsc(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    e = edges(out)
    need(len(e)==4 and [b-e[0] for b in e[1:]]==[296,4004,4300], 'horizontal rate')
    k = e[0]+592
    need(not any(clk[:k]+clk[k+3320:]), 'porch blanking')
    return octets(cells(clk,k,8,415))


case('525-line monochrome baseband','Raster timing',63,
     'https://www.analog.com/media/en/training-seminars/design-handbooks/high-speed-design-seminar/Section2.pdf#page=7',
     'OUT and CLK represent separate sync and monochrome brightness components of one 63.556 µs line with eight bars and both porches, excluding interlace, color burst and analog summing.',
     ntsc(),read_ntsc,trial('59',4560,('clk',1090)),trial('b0',4560,('out',44)))


def aux_request():
    # Sixteen pre-charge zeros followed by the sixteen sync zeros.
    fence = ['PIN OUT HIGH 32','PIN OUT LOW 32']
    code = ['DELAY 12','zeros:','PIN OUT LOW 8','PIN OUT HIGH 6','LOOP 16 zeros','DELAY 1','sync:','PIN OUT LOW 8','PIN OUT HIGH 6','LOOP 16 sync',
            'DELAY 1','PIN OUT HIGH 32','PIN OUT LOW 30','X_PAYLOAD','byte:']
    for i in range(7,-1,-1):
        code += [f'MANCHESTER {i}','SEND OUT MSB 8',f'SEND OUT MSB {2 if i==0 else 7}']
    return code+['JLAST done','NEXT','X_PAYLOAD','JMP byte','done:','DELAY 4']+fence


def read_dp(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    e = edges(out)
    need(e and out[0] and out[-1], 'drive window')
    halves = cells(out,e[0],144,8)
    need(halves[:64]==[0,1]*32, 'precharge or sync')
    delimiter = [1]*4+[0]*4
    need(halves[64:72]==halves[-8:]==delimiter and e[-1]-e[0]==1152, 'sync end or STOP')
    fields = octets(biphase(halves[72:-8]))
    need(fields[0]>>4==9 and fields[3]<16, 'native read or length')
    return fields


case('DisplayPort AUX native request','Display control',16,
     'https://glenwing.github.io/docs/DP-1.1.pdf#page=142',
     'OUT represents AUX+ during a 1 Mbit/s native read request with 32 zero symbols, illegal sync end and STOP, omitting the differential driver, release and reply.',
     aux_request(),read_dp,trial('90 00 00 0f',1200,('out',567),rx=bytes([1])*4),
     trial('90 02 02 05',1200,('out',1017),rx=bytes([1])*4),wide=False)


def serial(order='MSB'):
    return ['JMP start','byte:',f'SEND OUT {order} 6','PIN CLK HIGH 6',
            'PIN CLK LOW 4','LOOP 8 byte','RET','start:']


def sample(data,clock,n):
    e = edges(clock)
    need(not clock[0] and len(e)==2*n,'clock count')
    bits = []
    for i,(a,b) in enumerate(zip(e[::2],e[1::2])):
        need(b-a==6 and (not i or a-e[2*i-1]>=6),'clock shape')
        bits.append(stable(data,a-6,15))
    return bits,e


def read_hub(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    bits,e = sample(out,clk,32)
    latch = edges(aux)
    need(len(latch)==2 and latch[0]>e[-1]+6 and latch[1]-latch[0]==8,'latch window')
    return octets(bits)


case('HUB75 blanked row latch','Raster timing',12,
     'https://cdn-learn.adafruit.com/downloads/pdf/32x16-32x32-rgb-led-matrix.pdf#page=33',
     'OUT and CLK shift one 32-column red bit plane and AUX latches only after the external blank on IN, assuming fixed row selection and omitting other colors and grayscale.',
     serial()+['more:','PAYLOAD','CALL byte','JLAST blank','NEXT','JMP more','blank:',
               'WAIT IN HIGH 8','PIN AUX HIGH 8','PIN AUX LOW 8','TEST IN HIGH 4'],
     read_hub,trial('c3 a5 99 24',920,('clk',65),input=[(0,0),(690,1)]),
     trial('18 3c 7e ff',920,('aux',838),input=[(0,0),(832,1)]))


def st7920():
    code = serial()+['PIN AUX HIGH 12','BYTE 250','CALL byte','PAYLOAD']
    for j in range(2):
        code += [f'live{j}:','SEND OUT MSB 6','PIN CLK HIGH 6','PIN CLK LOW 4',f'LOOP 4 live{j}',
                 f'pad{j}:','PIN OUT LOW 6','PIN CLK HIGH 6','PIN CLK LOW 4',f'LOOP 4 pad{j}']
    return code + ['PIN AUX LOW 128']


def read_st(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    bits,e = sample(out,clk,24)
    cs = edges(aux)
    need(len(cs)==2 and cs[0]<e[0] and cs[1]>e[-1], 'active-high select')
    words = octets(bits)
    need(words[0]==0xfa and not ((words[1]|words[2])&15), 'serial prefix or nibble padding')
    return bytes([words[1]|(words[2]>>4)])


case('ST7920 serial data','Display control',8,
     'https://www.orientdisplay.com/wp-content/uploads/2022/08/ST7920.pdf#page=26',
     'AUX selects the controller while OUT sends sync, write and data flags then two zero-padded nibbles on CLK, assuming the target address was selected earlier.',
     st7920(),read_st,trial('a9',630,('clk',193)),trial('37',630,('out',436)))


def read_ccb(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    bits,e = sample(out,clk,32)
    ce = edges(aux)
    need(len(ce)==2 and e[15]<ce[0]<e[16] and ce[1]>e[-1], 'CCB address and data phases')
    need(uint(bits[:8])==0x14,'CCB B0 through B3 then A0 through A3')
    return octets(bits[8:],True)


case('LC72131 CCB synthesizer','Audio control',8,
     'https://www.onsemi.com/pdf/datasheet/lc72131k_kma-d.pdf#page=9',
     'OUT serializes the nibble-ordered IN1 address on CLK with AUX low then transfers 24 control bits with AUX high, ending before any tuning or lock behavior.',
     serial('LSB')+['BYTE 40','CALL byte','PIN AUX HIGH 12','data:','PAYLOAD','CALL byte',
                    'JLAST stop','NEXT','JMP data','stop:','PIN AUX LOW 12'],
     read_ccb,trial('51 18 21',690,('aux',111)),trial('d3 19 22',690,('clk',394)))


def read_l3(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    bits,e = sample(clk,bytes(1-x for x in out),24)
    v = octets(bits,True)
    mode = edges(aux)
    need(len(mode)==4 and e[15]<mode[0]<e[16] and e[31]<mode[1]<mode[2]<e[32]
         and mode[3]>e[-1] and mode[2]-mode[1]==8,'L3 address, data or halt')
    need(v[0]==0x14 and v[1]>>6==0 and v[2]>>6==1,'DATA0 register selection')
    return v[1:]


case('UDA1341 L3 direct controls','Audio control',8,
     'https://www.nxp.com/docs/en/data-sheet/UDA1341TS.pdf#page=11',
     'CLK sends the DATA0 address and two direct register bytes LSB first on the idle-high clock OUT, with AUX marking address, data and interbyte halt and no audio conversion.',
     ['JMP start','byte:','SEND CLK LSB 6','PIN OUT LOW 6','PIN OUT HIGH 4','LOOP 8 byte','RET',
      'start:','BYTE 20','CALL byte','PIN AUX HIGH 8','PAYLOAD','CALL byte','PIN AUX LOW 8',
      'PIN AUX HIGH 8','NEXT','PAYLOAD','CALL byte','PIN AUX LOW 16'],
     read_l3,trial('19 4c',568,('aux',273)),trial('26 51',568,('out',415)))


def dop():
    # A stereo pair spans 499 ticks. Alternate 249 and 250 ticks per slot.
    # All clock highs last five ticks including the return and next-byte load.
    code = ['JMP begin','slot:','SEND OUT MSB 1','PIN CLK HIGH 5']
    for i in range(1,24):
        low = 5 + (((i+1)*9)//24 - (i*9)//24)
        ops = ['PIN CLK LOW 1']
        if i==16:
            ops.append('NEXT')
        if i in (8,16):
            ops.append('PAYLOAD')
        code += ops + [f'SEND OUT MSB {low-len(ops)}',f'PIN CLK HIGH {1 if i==23 else 5}']
    code += ['RET','begin:','DELAY 20']
    for slot in range(4):
        if slot:
            code.append('NEXT')
        code += [f'BYTE {5 if slot<2 else 250}','PIN CLK LOW 1',
                 'PIN AUX LOW 2' if slot%2 else 'PIN AUX HIGH 1','CALL slot']
    return code + ['DELAY 2','PIN CLK LOW 16']


def read_dop(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    e,gates = edges(clk),edges(aux)
    need(len(e)==192 and len(gates)==4, 'four channel slots')
    need([k-gates[0] for k in gates]==[0,249,499,748], 'stereo cadence')
    need(e[-1]-gates[0]==997, 'sample pair length')
    bits = []
    for j,(a,b) in enumerate(zip(e[::2],e[1::2])):
        need(b-a==5 and (not j or a-e[2*j-1] in (5,6)), 'bit clock')
        need(stable(aux,a-1,6)==1-(j//24)%2,'left or right')
        bits.append(stable(out,a-1,6))
    raw = octets(bits)
    need(raw[::3]==b'\x05\x05\xfa\xfa','DSD markers')
    return bytes(v for i,v in enumerate(raw) if i%3)


case('DoP stereo marker pair','Digital audio',88,
     'https://dsd-guide.com/sites/default/files/white-papers/DoP_openStandard_1v1.pdf#page=2',
     'Two synthetic 24-bit stereo frames on OUT use alternating DoP markers, CLK and AUX as a left-aligned bench carrier at 88 MHz divided by 499, excluding sustained rate lock and playback.',
     dop(),read_dop,trial('96 69 55 aa aa 55 5a a5',1060,('aux',177)),
     trial('c3 5a 99 33 66 33 2d d2',1060,('clk',760)))


def subcode():
    # The simulated reader lowers SQCK for two microseconds before each sample.
    # Lead with ADR=1, control=0. The separator after relative time is fixed.
    code = ['JMP start','octet:','WAIT IN LOW 4','SEND OUT LSB 1','WAIT IN HIGH 4',
            'LOOP 8 octet','RET','start:','BYTE 1','CALL octet']
    for i in range(8):
        if i==5:
            code += ['BYTE 0','CALL octet']
        if i:
            code.append('NEXT')
        code += ['PAYLOAD','CALL octet']
    return code+['DELAY 29']


def read_subcode(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    # Sample after the assumed 187.5 ns response to each SQCK falling edge.
    need(all(out[:67]) and all(out[5187:]), 'Sub-Q ready or tail')
    bits = [stable(out,67+64*i,64) for i in range(80)]
    data = octets(bits,True)
    need(data[0]==1 and data[6]==0,'ADR or separator')
    fields = data[1:6]+data[7:]
    for v,limit in zip(fields,(100,100,100,60,75,100,60,75)):
        need((v&15)<10 and 10*(v>>4)+(v&15)<limit,'Sub-Q BCD')
    return fields


def sub_trial(values,index):
    return trial(values,5220,('out',index),input=[(64+i*32,i%2) for i in range(160)])


case('CXD3021R CD Sub-Q readout','Optical media',16,
     'https://www.bitsavers.org/components/sony/_dataSheets/cxd-3021R_CD_DSP.PDF#page=72',
     'After assumed successful CRC load, OUT returns 80 Sub-Q bits LSB first within each byte to a synthetic 250 kHz SQCK on IN with falling-edge launch assumed, excluding optical decoding and SCOR.',
     subcode(),read_subcode,sub_trial('03 01 01 12 40 32 03 50',881),
     sub_trial('16 01 02 03 17 51 28 42',4631),wide=False)
