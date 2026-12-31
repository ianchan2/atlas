"""Complete, bounded transactions with synthetic peers.

Requests are decoded from pin levels. Actual received bytes are checked against
the peer fixture by the runner. Where a final status byte is documented, discard
the entire result on a nonzero status. A failed TEST or WAIT faults the lane.
No test is connected to a physical device.
"""

CASES = []


def case(name, family, mhz, url, scope, asm, decoder, trials, wide=True):
    CASES.append(dict(name=name, family=family, clock=mhz, wide=wide, url=url,
                      asm='\n'.join(asm+['HALT']), decode=decoder, scope=scope, trials=trials))


def trial(tx, response, expected, duration, points, damage):
    wire = []
    last = 1
    for k,v in points:
        if v!=last:
            wire.append((k,v))
        last = v
    assert last==1
    return dict(tx=bytes(tx), rx=bytes(response), expected=bytes(expected),
                ticks=duration, input=wire, damage=damage)


def check(ok, why):
    if not ok:
        raise ValueError(why)


def flat(pin, a, b):
    check(0<=a<b<=len(pin) and pin.count(pin[a],a,b)==b-a,'glitch or short interval')
    return pin[a]


def pulses(pin, active=1):
    check(pin[0]!=active and pin[-1]!=active, 'idle polarity')
    a = [k for k in range(1,len(pin)) if pin[k]==active and pin[k-1]!=active]
    z = [k for k in range(1,len(pin)) if pin[k]!=active and pin[k-1]==active]
    return list(zip(a,z))


def clocks(pin, n, half):
    p = pulses(pin)
    check(len(p)==n and all(b-a==half and a==p[0][0]+i*2*half
                            for i,(a,b) in enumerate(p)), 'clock timing')
    return [a for a,b in p]


def bits(v, n=8, little=False):
    return [v>>i & 1 for i in (range(n) if little else reversed(range(n)))]


def number(seq, little=False):
    v = 0
    for b in (seq[::-1] if little else seq):
        v = v*2+b
    return v


def octets(seq, little=False):
    check(len(seq)%8==0,'short octet')
    return bytes(number(seq[i:i+8],little) for i in range(0,len(seq),8))


def crc8(data, poly=7):
    r = 0
    for b in data:
        r ^= b
        for _ in range(8):
            r = ((r<<1)&255) ^ (poly if r&128 else 0)
    return r


def pmbus():
    # External open-drain buffer. CLK high sinks SCL, OUT high releases SDA.
    p = ['RESET_CODEC','LDX 7','POLY_HI_X','PIN OUT LOW 10']
    for b in (0xb4, None, 0xb5):
        if b==0xb5:
            p += ['PIN CLK HIGH 2','PIN OUT HIGH 8','PIN CLK LOW 10','PIN OUT LOW 10']
        p += ['PIN CLK HIGH 1']
        p += ['PAYLOAD','X_PAYLOAD'] if b is None else [f'BYTE {b}',f'LDX {b}']
        for i in range(7,-1,-1):
            if i!=7:
                p += ['PIN CLK HIGH 3']
            p += ['SEND OUT MSB 6', f'CRCP {i}', 'PIN CLK LOW 10']
        p += ['PIN CLK HIGH 2','PIN OUT HIGH 8','PIN CLK LOW 5','TEST IN LOW 5']
    for i in range(3):
        p += [f'read{i}:','PIN CLK HIGH 2','PIN OUT HIGH 8',
              'PIN CLK LOW 5','TAKE IN MSB 1','X_RX','CRCP 0',f'LOOP 8 read{i}','DELAY 1']
        if i<2:
            p += ['PIN CLK HIGH 1','NEXT','PIN OUT LOW 8','PIN CLK LOW 10']
        else:
            p += ['PIN CLK HIGH 2','PIN OUT HIGH 8','PIN CLK LOW 10']
    return p+['PIN CLK HIGH 2','PIN OUT LOW 8','PIN CLK LOW 10','PIN OUT HIGH 10',
              'X_CRC_HI','RX_X']


def power_reply(cmd,lo,hi):
    check_byte = crc8([0xb4,cmd,0xb5,lo,hi])
    points = [(k+d,v) for k in (173,353,563) for d,v in ((3,0),(21,1))]
    for k,v in zip((583,763,943),(lo,hi,check_byte)):
        points += [(k+3+20*i,b) for i,b in enumerate(bits(v))]+[(k+162,1)]
    return trial([cmd,0,0],[lo,hi,0],[cmd],1170,points,('out',258))


def read_power(out,clk,aux):
    s = pulses(clk)
    check(len(s)==56 and all(b-a==10 for a,b in s) and not any(aux),'clock count or width')
    low = [a for a,_ in s]
    check(all(b-a==(30 if i==18 else 20) for i,(a,b) in enumerate(zip(low,low[1:]))),'SCL gap')
    check(out[low[0]-11] and not flat(out,low[0]-10,low[0]),'START')
    check(flat(out,low[18]+3,low[18]+20) and not flat(out,low[18]+20,low[19]),'repeated START')
    slots = [flat(out,a+4,a+20) for a in low[:18]+low[19:]]
    addr,command,raddr = (number(slots[i:i+8]) for i in (0,9,18))
    check((addr,raddr)==(0xb4,0xb5) and command in (0x88,0x8b),'PMBus command')
    check(all(slots[8:27:9]) and slots[27:54]==([1]*8+[0])*2+[1]*9,'ACK slots and final NACK')
    check(not slots[-1] and flat(out,low[-1]+20,len(out)), 'STOP')
    return bytes([command])


case('PMBus telemetry with PEC','Power telemetry',2,
     'https://software-dl.ti.com/msp430/msp430_public_sw/mcu/msp430/PMBusLib/1_00_00_00/exports/msp430_pmbuslib_1_00_00_00/docs/Users_Guide/html/ch01_Protocol.html',
     'At 100 kHz SCL the lane reads VIN or VOUT at address 5A via OUT, inverted CLK and IN, checks three ACKs and returns the raw little-endian word plus CRC-8 residue without scaling or clock stretching.',
     pmbus(),read_power,[power_reply(0x88,0x64,0xf1),power_reply(0x8b,0xc0,0x02)])


def clause45():
    # Read the PMA/PMD identifier registers with separate address and read frames.
    p = ['PIN AUX HIGH 8']
    for frame in range(2):
        for part in range(2):
            label = f'pre{frame}{part}'
            p += [label+':','PIN CLK HIGH 8','PIN CLK LOW 6',f'LOOP {16-part} {label}','DELAY 1']
        p += ['PIN CLK HIGH 8','PIN CLK LOW 1']
        for i,v in enumerate((0x0086,0x3087)[frame].to_bytes(2,'big')):
            p += [f'BYTE {v}']
            for j in range(8):
                if frame and i==1 and j==6:
                    p += ['PIN AUX LOW 1','PIN OUT HIGH 6']
                else:
                    p += [f'SEND OUT MSB {6 if j==0 else 7}']
                p += ['PIN CLK HIGH 8','PIN CLK LOW 1']
        if not frame:
            for k in range(2):
                p += ['BYTE 0' if k==0 else 'PAYLOAD']
                for j in range(8):
                    p += [f'SEND OUT MSB {6 if j==0 else 7}','PIN CLK HIGH 8','PIN CLK LOW 1']
            p += ['PIN OUT HIGH 7']
        else:
            # Qualify the second turnaround bit while the PHY drives zero.
            p[-2:] = ['PIN CLK HIGH 2','TEST IN LOW 6','PIN CLK LOW 1']
            for k in range(2):
                if k:
                    p += ['NEXT']
                p += [f'DELAY {6 if k else 7}']
                for j in range(8):
                    p += ['PIN CLK HIGH 2','TAKE IN MSB 6','PIN CLK LOW 8']
                p[-1] = 'PIN CLK LOW 1'
    return p+['DELAY 10']


def phy(reg,result):
    data = bits(result,16)
    points = [(8+111*16-5,0)] + [(8+(112+i)*16-5,v) for i,v in enumerate(data)]
    return trial([reg,0],result.to_bytes(2,'big'),[reg],2070,points+[(2050,1)],('aux',1772))


def read_phy(out,clk,aux):
    rise = clocks(clk,128,8)
    data = [flat(out,t-4,t+8) for t in rise]
    check(aux[:rise[109]+8].count(0)==0 and not any(aux[rise[110]-5:]), 'MDIO turn')
    check(all(data[:32]) and all(data[64:96]),'preambles')
    check(number(data[32:48])==0x86 and number(data[96:110])==0xc21,'ST, OP, PRTAD, DEVAD, TA')
    reg = number(data[48:64])
    check(reg in (2,3) and all(data[110:]),'identifier address or release')
    return bytes([reg])


case('Clause 45 register read','Ethernet management',16,
     'https://www.ti.com/lit/ug/spruj61/spruj61.pdf#page=191',
     'The lane addresses PMA/PMD register 2 or 3 at port 1 then reads a 16-bit ID at 1 MHz CLK, releasing OUT by AUX and checking the IN turnaround zero without modeling an analog PHY.',
     clause45(),read_phy,[phy(2,0x01b4),phy(3,0x92a0)])


def esc_read():
    # SPI mode 1. The prior-error indication precedes the first clock.
    p = ['PIN AUX HIGH 8','TEST IN HIGH 7']
    for byte in range(5):
        if byte:
            p += ['NEXT']
        p += ['PAYLOAD']
        for bit in range(8):
            p += ['PIN CLK HIGH 1','SEND OUT MSB 7','PIN CLK LOW 2',
                  f'TAKE IN MSB {4 if bit==7 and byte!=4 else 6}']
    return p+['PIN AUX LOW 8']


def esc_fixture(address,irq,v):
    req = ((address<<3)|3).to_bytes(2,'big')+bytes.fromhex('ff00ff')
    rsp = irq.to_bytes(2,'little')+bytes([0xff])+v.to_bytes(2,'little')
    points = [(0,1)]+[(18+16*i,b) for i,b in enumerate(bits(int.from_bytes(rsp,'big'),40))]
    return trial(req,rsp,address.to_bytes(2,'big'),682,points+[(657,1)],('out',40))


def read_esc(out,clk,aux):
    rise = clocks(clk,40,8)
    check(all(aux[:rise[-1]+16]) and not any(aux[rise[-1]+16:]), 'SEL')
    req = octets([flat(out,t+3,t+14) for t in rise])
    cmd = int.from_bytes(req[:2],'big')
    check(cmd&7==3 and req[2:]==b'\xff\x00\xff','wait, prefetch or termination')
    return (cmd>>3).to_bytes(2,'big')


case('ET1100 PDI read with wait','EtherCAT process interface',16,
     'https://download.beckhoff.com/download/document/io/ethercat-development-products/ethercat_et1100_datasheet_v2i1.pdf#page=80',
     'A 1 MHz mode-1 read checks prior status on IN, sends a two-byte address, wait and explicit final-byte termination on OUT with AUX select, returning interrupt and data bytes without an EtherCAT network.',
     esc_read(),read_esc,[esc_fixture(0x1000,0x0100,0x531a),esc_fixture(0x1012,0x0200,0x946b)])


def search():
    # Choose the zero branch on every discrepancy. A first bit of one requires
    # a zero complement. A first zero selects zero for either 00 or 01.
    p = ['RESET_CODEC','LDX 49','POLY_HI_X','DELAY 1','PIN OUT LOW 1','DELAY 499',
         'PIN OUT HIGH 70','TEST IN LOW 1','DELAY 428','TEST IN HIGH 1']
    p += ['PIN OUT LOW 62','PIN OUT HIGH 8']*4+['PIN OUT LOW 6','PIN OUT HIGH 64']*4
    p += ['bit:','PIN OUT LOW 6','PIN OUT HIGH 9','TAKE IN LSB 1','X_RX','CRCP 7',
          'ANDI 128','JXZ zero','DELAY 50','PIN OUT LOW 6','PIN OUT HIGH 9',
          'TEST IN LOW 55','PIN OUT LOW 6','PIN OUT HIGH 60','JMP more',
          'zero:','DELAY 49','PIN OUT LOW 6','PIN OUT HIGH 64',
          'PIN OUT LOW 62','PIN OUT HIGH 6','more:','LOOP 8 bit','DELAY 1',
          'JLAST done','NEXT','JMP bit','done:','X_CRC_HI','RX_X']
    return p


def search_reply(prefix, discrepancy):
    # A second participant differs at the specified zero bit and withdraws.
    r = 0
    data = [b for v in prefix for b in bits(v,little=True)]
    for b in data:
        r = (r>>1) ^ (0x8c if (r^b)&1 else 0)
    data += bits(r,little=True)
    assert not data[discrepancy]
    points = [(540,0),(675,1)]
    for i,b in enumerate(data):
        t = 1564+210*i+4*(i//8)
        if not b:
            points += [(t+5,0),(t+40,1)]
        if b or i==discrepancy:
            points += [(t+75,0),(t+110,1)]
    return trial(bytes(8),prefix+b'\0',prefix,15060,points,('out',1718))


def read_search(out,clk,aux):
    p = pulses(out,0)
    check(len(p)==201 and p[0][1]-p[0][0]==500 and p[1][0]-p[0][1]>=480,'reset')
    check([z-a for a,z in p[1:9]]==[62]*4+[6]*4,'Search ROM')
    check(all(70<=b-a<=74 for (a,_),(b,_) in zip(p[1:],p[2:])), 'slot spacing')
    data = []
    for i in range(9,len(p),3):
        x,y,z = (b-a for a,b in p[i:i+3])
        check(x==y==6 and z in (6,62),'read pair and branch')
        data.append(int(z==6))
    check(crc8(octets(data),0x31)==0,'Dallas CRC-8')
    return octets(data[:56],True)


case('1-Wire Search ROM pass','Multidrop discovery',1,
     'https://www.analog.com/en/resources/app-notes/1wire-search-algorithm.html',
     'A 1 MHz lane resets an externally buffered open-drain bus on OUT, detects presence on IN, follows 64 live arbitration triplets preferring zero and returns seven ID bytes plus CRC residue in one pass without further enumeration.',
     search(),read_search,[search_reply(bytes.fromhex('28 06 91 02 01 33 04'),8),
                           search_reply(bytes.fromhex('23 a2 46 02 03 79 01'),10)],False)


def xor(data):
    x = 0
    for v in data:
        x ^= v
    return x


def serial_peer(start, data, period, even=False):
    wire = []
    for v in data:
        frame = [0]+bits(v,little=True)
        if even:
            frame += [sum(frame)%2]
        wire += frame+[1]
    return [(start+i*period,b) for i,b in enumerate(wire)]


def read_serial(out, enable, dt, count, even=False):
    # Check every interval as well as direction turnaround. Any gaps are marks.
    gate = pulses(enable)
    check(len(gate)==1, 'single transmit window')
    a,z = gate[0]
    p = out.index(0)
    check(a<=p<=a+dt, 'enable lead')
    values = []
    for i in range(count):
        start = out.index(0,p)
        check(start-p<dt, 'octet spacing')
        size = 11 if even else 10
        cells = [flat(out,t,t+dt) for t in range(start,start+size*dt,dt)]
        check(cells[0]==0 and cells[-1]==1 and (not even or sum(cells[1:-1])%2==0),
              'start, parity or stop')
        values.append(number(cells[1:9],True))
        p = start+size*dt
    check(p<=z<p+dt and all(out[p:]),'release')
    return bytes(values)


def bad_status():
    return ['JMP complete','bad:','LDX 255','RX_X','JLAST complete','NEXT','JMP bad','complete:']


def tformat():
    # At 2.5 Mbit/s the next delimiter arrives ten issue clocks after the
    # stop sample. Unroll the short receive path to meet this budget.
    p = ['PAYLOAD','PIN AUX HIGH 4','PIN OUT LOW 20']+['SEND OUT LSB 20']*8
    p += ['PIN OUT HIGH 20','PIN AUX LOW 1']
    for i in range(6):
        p += ['WAIT IN LOW 16','DELAY 7','TEST IN LOW 20']+['TAKE IN LSB 20']*8
        p += ['TEST IN HIGH 1']
        if i==0:
            p += ['X_PAYLOAD','X_XOR_RX','JXZ echoed','JMP bad','echoed:','X_RX']
        else:
            p += ['X_XOR_RX']
        p += ['NEXT' if i<5 else 'RX_X']
    return p+bad_status()


def t_reply(cmd,position):
    data = bytes([cmd,0])+position.to_bytes(3,'little')
    wire = serial_peer(285,data+bytes([xor(data)]),20)
    return trial([cmd]+[0]*5,data+b'\0',[cmd],1550,wire,('out',181))


def read_t(out,clk,aux):
    cmd = read_serial(out,aux,20,1)
    check(cmd[0] in (2,138) and not any(clk),'single or multi-turn control field')
    return cmd


# Control field codes https://www.adk-auto.com/Product_details/7.html
case('Tamagawa T-Format readout','Encoder bus',50,
     'https://www.ti.com/lit/ug/tidue74f/tidue74f.pdf#page=7',
     'At 2.5 Mbit/s OUT requests ID0 or ID1 with AUX direction, and IN returns the echoed control, status, three position bytes and lane CRC residue for x⁸ + 1, assuming the scripted cable delay.',
     tformat(),read_t,[t_reply(2,0x251a08),t_reply(138,0x000713)])


def link_crc(data):
    r = 0
    for v in data:
        r ^= v
        for _ in range(8):
            r = r>>1 ^ (0xa6bc if r&1 else 0)
    return r ^ 65535


def dnp():
    # Hardware processes the reflected input order. The complete header,
    # including the complemented FCS, leaves A366 in the left-shifting unit.
    p = ['JMP begin','put:','PIN OUT LOW 52']+['SEND OUT LSB 52']*8
    p += ['PIN OUT HIGH 52','RET','get:','WAIT IN LOW 16','DELAY 23','TEST IN LOW 52']
    p += ['TAKE IN LSB 52']*8+['TEST IN HIGH 1','X_RX']+[f'CRCP {i}' for i in range(8)]
    p += ['RET','begin:','RESET_CODEC','LDX 61','POLY_HI_X','LDX 101','POLY_LO_X',
          'PIN AUX HIGH 4']
    for v in (5,100,5,201,None,0,1,0):
        p += ['PAYLOAD' if v is None else f'BYTE {v}','CALL put']
    p += ['NEXT','PAYLOAD','CALL put']*2+['PIN AUX LOW 1']
    for i,v in enumerate((5,100,5,11,1,0)):
        p += ['CALL get',f'XORI {v}',f'JXZ ok{i}','JMP bad',f'ok{i}:']
    p += ['NEXT','CALL get','X_PAYLOAD','X_XOR_RX','JXZ match','JMP bad','match:',
          'NEXT','CALL get','JRXZ high','JMP bad','high:','NEXT','CALL get',
          'NEXT','CALL get','NEXT','X_CRC_HI','XORI 163','JXZ residue','JMP bad',
          'residue:','X_CRC_LO','XORI 102','RX_X']
    return p+bad_status()


def dnp_reply(remote):
    query = bytes([5,100,5,201,remote,0,1,0])
    reply = bytes([5,100,5,11,1,0,remote,0])
    request_crc = link_crc(query).to_bytes(2,'little')
    reply_crc = link_crc(reply).to_bytes(2,'little')
    return trial(bytes([remote])+request_crc+bytes([remote,0,0,0,0]),
                 bytes([0,0,0,remote,0])+reply_crc+b'\0',[remote],
                 11100,serial_peer(5750,reply+reply_crc,52),('aux',390))


def read_dnp(out,clk,aux):
    p = read_serial(out,aux,52,10)
    check(not any(clk) and p[:4]==bytes.fromhex('05 64 05 c9') and p[5:8]==b'\0\1\0',
          'link request')
    check(int.from_bytes(p[-2:],'little')==link_crc(p[:8]),'DNP3 link CRC')
    return p[4:5]


case('DNP3 link status','Supervisory telemetry',1,
     'https://www.xylem.com/siteassets/brand/flygt/resources/flygt-resources/protocol-translator-dnp3-user-manual.pdf#page=13',
     'At 1 MHz ÷ 52 OUT polls an outstation with host CRC, AUX changes direction, and the lane checks the IN reply header, swapped addresses and DNP CRC, returning the responding station and final status without application objects.',
     dnp(),read_dnp,[dnp_reply(7),dnp_reply(21)])


def hiperface():
    # Transmit even parity using the high feedback bit. During receive use
    # CRC_HI as a saved byte XOR. X assembles bits 0..6 plus their parity.
    p = ['JMP start','send:','TX_X','PIN OUT LOW 103']
    for i in range(8):
        p += [f'CRCP {i}',f'SEND OUT LSB {102 if i==7 else 103}']
    p += ['X_CRC_HI','TX_X','SEND OUT MSB 104','PIN OUT HIGH 104','RET',
          'receive:','WAIT IN LOW 16','DELAY 49','TEST IN LOW 103','LDX 0']
    for i in range(7):
        p += ['TAKE IN MSB 1',f'J1 one{i}','DELAY 2',f'JMP joined{i}',f'one{i}:',
              f'XORI {128+(1<<i)}','DELAY 2',f'joined{i}:','DELAY 98']
    p += ['TAKE IN MSB 1','J1 msb','DELAY 2','JMP low','msb:','XORI 128',
          'DELAY 2','JMP high']
    for label in ('low','high'):
        p += [label+':','RX_X','ANDI 128',f'JXZ even{label}', 'DELAY 1',
              f'DELAY {94 if label=="low" else 92}','TEST IN HIGH 1',f'JMP got{label}',
              f'even{label}:',f'DELAY {94 if label=="low" else 92}','TEST IN LOW 1',
              'DELAY 2',f'got{label}:','X_RX','ANDI 127', 'XORI 128' if label=='high' else 'DELAY 1',
              'RX_X','DELAY 97','TEST IN HIGH 1','X_CRC_HI','X_XOR_RX','CRC_HI_X','RET']
    p += ['start:','PIN AUX HIGH 4']
    for source in (['X_PAYLOAD'],['LDX 66'],['X_PAYLOAD','XORI 66']):
        p += ['RESET_CODEC','LDX 128','POLY_HI_X']+source+['CALL send']
    p += ['PIN AUX LOW 1','RESET_CODEC','DELAY 4000','DELAY 1700','CALL receive',
          'X_PAYLOAD','X_XOR_RX','JXZ addr','JMP bad','addr:','NEXT','CALL receive',
          'X_RX','XORI 66','JXZ code','JMP bad','code:']
    p += ['NEXT','CALL receive']*5
    p += ['RX_X','DELAY 4000','DELAY 1900']
    return p+bad_status()


def hip_reply(addr,pos):
    raw = bytes([addr,66])+pos.to_bytes(4,'big')
    inp = serial_peer(9500,raw+bytes([xor(raw)]),104,True)
    return trial([addr]+[0]*6,raw+b'\0',[addr],23500,inp,('out',68))


def read_hip(out,clk,aux):
    req = read_serial(out,aux,104,3,True)
    check(not any(clk) and 64<=req[0]<=95 and req[1]==66 and not xor(req),'position request')
    return req[:1]


case('HIPERFACE absolute position','Motor feedback',1,
     'https://cdn.sick.com/media/docs/5/65/865/Operating_instructions_Specification_Hiperface%C2%AE_Motor_feedback_protocol_en_IM0064865.PDF#page=18',
     'At 1 MHz ÷ 104 OUT issues Read Position with AUX direction, then the lane checks even parity, address, opcode and XOR on IN, returning four position bytes and a residue without the analog track.',
     hiperface(),read_hip,[hip_reply(64,0x00312681),hip_reply(73,0x470120ef)])


def ddc():
    # SDA=OUT, SCL=~CLK. ACK high phases stretch while the controller
    # checks the byte. No target-side clock stretching is assumed.
    p = ['JMP begin','put:','PIN CLK HIGH 2','SEND OUT MSB 6','PIN CLK LOW 6',
         'LOOP 8 put','DELAY 1','PIN CLK HIGH 2','PIN OUT HIGH 6',
         'PIN CLK LOW 4','TEST IN LOW 4','RET',
         'get:','PIN CLK HIGH 2','PIN OUT HIGH 6','PIN CLK LOW 5',
         'TAKE IN MSB 1','LOOP 8 get','DELAY 1','X_XOR_RX','CRC_HI_X','RET',
         'ack:','PIN CLK HIGH 2','PIN OUT LOW 6','PIN CLK LOW 8','RET',
         'stop:','PIN CLK HIGH 2','PIN OUT LOW 6','PIN CLK LOW 8','PIN OUT HIGH 8','RET',
         'begin:','PIN OUT LOW 8']
    for v in (0x6e,0x51,0x82,1):
        p += [f'BYTE {v}','CALL put']
    p += ['PAYLOAD','CALL put','X_PAYLOAD','CRC_LO_X','XORI 188','TX_X','CALL put',
          'CALL stop']+['DELAY 4000']*10
    p += ['PIN OUT LOW 8','BYTE 111','CALL put','LDX 80']
    for i,b in enumerate((0x6e,0x88,2,0,None)):
        p += ['CALL get']
        p += ['X_RX',f'XORI {b}'] if b is not None else ['X_CRC_LO','X_XOR_RX']
        p += [f'JXZ ok{i}','JMP abort',f'ok{i}:','X_CRC_HI','CALL ack']
    p += ['CALL get','CALL ack','NEXT']*5
    p += ['CALL get','PIN CLK HIGH 8','PIN CLK LOW 8','CALL stop','RX_X',
          'JMP complete','abort:','PIN CLK HIGH 8','PIN CLK LOW 8','CALL stop']
    return p+bad_status()[1:]


def ddc_reply(vcp,current):
    raw = bytes([0x6e,0x88,2,0,vcp,0,0,100,0,current])
    points = []
    # IN is the display's open-drain contribution. Release each ACK only
    # after SCL goes low again, including the controller's processing time.
    for t,z in zip((13,162,311,460,609,761,40946), (162,311,460,609,761,909,41095)):
        points += [(t+130,0),(z+1,1)]
    # 128 read ticks, two result operations, return and ACK handler.
    starts = [41095+159*i for i in range(5)]+[41890+155*i for i in range(6)]
    for t,v,d in zip(starts,raw+bytes([80^xor(raw)]),[139]*5+[134]*5+[132]):
        points += [(t+2+16*i,b) for i,b in enumerate(bits(v))]+[(t+d+1,1)]
    return trial([vcp,0,0,0,0,0],[0,0,100,0,current,0],[vcp],42900,points,('out',650))


def read_ddc(out,clk,aux):
    low = pulses(clk)
    check(len(low)==164 and all(b-a==8 for a,b in low) and not any(aux),'DDC clock')
    check(low[55][0]-low[54][1]>=40008,'display preparation time')
    for i in (0,55):
        t = low[i][0]
        check(out[t-12] and not flat(out,t-11,t),'START')
    for i in (54,163):
        t = low[i][0]
        check(not flat(out,t+2,t+16) and out[t+16],'STOP')
    values = []
    for k in [0,9,18,27,36,45,55]:
        t = low[k][0]
        check(all(low[k+i][0]==t+16*i for i in range(9)),'write clocks')
        values.append(number([flat(out,a+3,b+8) for a,b in low[k:k+8]]))
        check(flat(out,t+130,t+144),'release for ACK')
    check(values[:4]==[110,81,130,1] and values[-1]==111 and not xor(values[:-1]),'Get VCP')
    for j in range(11):
        chunk = low[64+9*j:73+9*j]
        check(all(flat(out,a+3,b+8) for a,b in chunk[:8]),'read without contention')
        a,b = chunk[-1]
        check(flat(out,a+3,b+8)==(j==10),'final NACK')
    return bytes([values[4]])


case('DDC/CI Get VCP Feature','Display management',1,
     'https://glenwing.github.io/docs/VESA-DDCCI-1.1.pdf#page=19',
     'A 1 MHz controller requests brightness or contrast over externally buffered OUT and inverted CLK, waits 40 ms, validates the IN reply including virtual-address XOR and returns type, maximum, current and residue, assuming a ready display.',
     ddc(),read_ddc,[ddc_reply(16,40),ddc_reply(18,73)])


def transfer():
    # Synthetic RT-to-controller transfer. OUT drives one command through a
    # bipolar transceiver enabled by AUX. IN is the receiver's sliced level.
    p = ['PIN AUX HIGH 8','PIN OUT HIGH 90','PIN OUT LOW 88','X_PAYLOAD']
    for _ in range(2):
        for i in range(7,-1,-1):
            p += [f'MANCHESTER {i}','SEND OUT MSB 30',f'SEND OUT MSB {29 if i else 27}']
        p += ['NEXT','X_PAYLOAD']
    p += ['MANCHESTER 0','SEND OUT MSB 30','SEND OUT MSB 30',
          'PIN AUX LOW 1','PIN OUT HIGH 1','RESET_CODEC','LDX 128','POLY_HI_X',
          'WAIT IN LOW 16','DELAY 102']
    for word in range(2):
        if word:
            # The status word ends and data sync starts with opposite polarity.
            p += ['TEST IN LOW 90','TEST IN HIGH 90']
        for byte in range(2):
            k = word*2+byte
            p += [f'd{k}:','TAKE IN MSB 1','X_RX','CRCP 0',f'J1 one{k}',
                  'DELAY 26','TEST IN HIGH 1',f'JMP tail{k}',
                  f'one{k}:','DELAY 25','TEST IN LOW 1','DELAY 2',
                  f'tail{k}:','DELAY 25',f'LOOP 8 d{k}']
            p += ['NEXT' if byte==0 else 'DELAY 1']
        # The parity of each group of sixteen bits determines both half-tests.
        p += ['X_CRC_HI',f'JXZ mark{word}','DELAY 1','TEST IN LOW 30',
              'TEST IN HIGH 1',f'JMP end{word}',f'mark{word}:','TEST IN HIGH 30',
              'TEST IN LOW 1','DELAY 2',f'end{word}:']
        if word==0:
            p += ['NEXT','RESET_CODEC','LDX 128','POLY_HI_X','DELAY 20']
    return p+['DELAY 30']


def rt(station,datum,delay):
    cmd = (station<<11)|0x421
    request = cmd.to_bytes(2,'big')+bytes([1-sum(bits(cmd,16))%2])+bytes(3)
    peer = []
    for sync,w in [(1,station<<11),(0,datum)]:
        b = bits(w,16)
        peer += [sync]*3+[1-sync]*3
        for v in b+[1-sum(b)%2]:
            peer += [v,1-v]
    times = [(1208+delay+30*i,v) for i,v in enumerate(peer)]+[(3620+delay,1)]
    rx = b'\1\1'+(station<<11).to_bytes(2,'big')+datum.to_bytes(2,'big')
    return trial(request,rx,[station],4300,times,('out',1115))


def read_rt(out,clk,aux):
    # A rising enable at tick zero leaves no edge before the first sample.
    check(not any(clk) and aux[:1208].count(1)==1208 and not any(aux[1208:]),'drive window')
    check(flat(out,8,98) and not flat(out,98,188) and all(out[1209:]),'command sync')
    halves = [flat(out,k,k+30) for k in range(188,1208,30)]
    check(all(a^b for a,b in zip(halves[::2],halves[1::2])),'command midpoint')
    data = halves[::2]
    check(sum(data)%2 and number(data[5:16])==0x421,'transmit, subaddress, count and parity')
    return bytes([number(data[:5])])


case('MIL-STD-1553B one-word transfer','Avionics framing',60,
     'https://milstd1553.com/wp-content/uploads/2012/12/MIL-STD-1553B.pdf#page=13',
     'At 1 Mbit/s OUT requests one synthetic telemetry word with AUX enable, then receives the terminal status and data on IN, checking midpoint polarity and both parity bits with terminal ID comparison left to the host.',
     transfer(),read_rt,[rt(3,0x61a7,360),rt(4,0x35f9,480)])


def guarding():
    """One CANopen guard poll. The two chosen replies share a stuffing map."""
    p = []
    for i in range(5):
        if i:
            p += ['NEXT']
        p += ['PAYLOAD']
        p += ['SEND OUT MSB 40']*(7 if i<4 else 4)
        if i<4:
            p += ['SEND OUT MSB 38']
    # Check the poll ACK and then look for a reply after EOF and intermission.
    p += ['PIN OUT HIGH 60','TEST IN LOW 40','TEST IN HIGH 1','RESET_CODEC',
          'LDX 139','POLY_HI_X','LDX 50','POLY_LO_X','NEXT','DELAY 373',
          'WAIT IN LOW 16','DELAY 17']
    def sample_run(name,count):
        return [name+':','TAKE IN MSB 1','X_RX','CRCP 0','DELAY 35',f'LOOP {count} {name}','DELAY 1']
    p += sample_run('prefix',11)
    p += ['TAKE IN MSB 1','X_RX','CRCP 0','X_PAYLOAD','X_XOR_RX','JXZ address',
          'JMP bad','address:','NEXT','DELAY 32']
    p += sample_run('rtr',2)+['TEST IN HIGH 40']  # prescribed stuff bit
    p += sample_run('payload',12)+['TAKE IN MSB 1','X_RX','CRCP 0','NEXT','DELAY 36']
    p += sample_run('fcs',15)
    p += ['TEST IN HIGH 1','X_CRC_HI','JXZ lo','JMP bad','lo:','X_CRC_LO',
          'JXZ good','JMP bad','good:','DELAY 13','PIN OUT LOW 40','PIN OUT HIGH 20']
    return p+['TEST IN HIGH 40']*8+['RX_X']+bad_status()


def guard_peer(tx,node,status,t):
    body = [0]+bits(0x700+node,11)+bits(1,7)+bits(status)
    r = 0
    for bit in body:
        r = ((r<<1)&32767) ^ (0x4599 if (r>>14)^bit else 0)
    wire = []
    for b in body+bits(r,15):
        wire.append(b)
        if len(wire)>=5 and len(set(wire[-5:]))==1:
            wire.append(1-b)
    assert len(wire)==43 and wire[14]==1
    points = [(1481,0),(1521,1)]+[(t+40*i,b) for i,b in enumerate(wire+[1])]
    return trial(bytes.fromhex(tx)+bytes([node,0,0]),bytes(5)+bytes([node,status,0]),[node],
                 4900,points,('out',t+1780))


def read_guard(out,clk,aux):
    # Destuff the entire remote frame rather than comparing a packed fixture.
    start = out.index(0)
    raw = [flat(out,k,k+40) for k in range(start,start+1440,40)]
    data = []
    i = 0
    while i<len(raw):
        data.append(raw[i])
        i += 1
        if i>=5 and raw[i-5:i] in ([1]*5,[0]*5):
            check(i<len(raw) and raw[i]!=raw[i-1],'stuff bit')
            i += 1
    check(len(data)==34 and data[0]==0 and number(data[12:19])==65,'remote frame DLC 1')
    node = number(data[1:12])-0x700
    check(1<=node<=127,'guard identifier')
    word = number(data)
    for k in range(33,14,-1):
        if word>>k:
            word ^= 0xc599 << (k-15)
    check(not word,'CAN CRC-15')
    ack = out.index(0,start+1440)
    check(ack>=start+48*40+44*40 and not flat(out,ack,ack+40) and all(out[ack+40:]),
          'intermission and reply ACK')
    return bytes([node])


case('CANopen node guarding','Fieldbus supervision',10,
     'https://download.beckhoff.com/download/Document/io/fieldbus-box/fbb-x510en.pdf#page=27',
     'One 250 kbit/s remote poll on OUT checks the IN ACK and receives node and state with CRC-15 before acknowledging, assuming idle access, host-packed request, fixed reply stuffing sites and prior toggle history.',
     guarding(),read_guard,[guard_peer('708830b82f',8,133,2100),
                            guard_peer('76883be69f',104,132,2300)],False)


def hostlink():
    # 7E2. The eighth shift contains wire parity, included in the XOR test.
    p = ['JMP begin','put:','PIN OUT LOW 104']+['SEND OUT LSB 104']*8
    p += ['PIN OUT HIGH 208','RET','get:','WAIT IN LOW 16','DELAY 49',
          'TEST IN LOW 103','LDX 0']
    for i in range(8):
        p += ['TAKE IN MSB 1',f'J1 set{i}','DELAY 2',f'JMP got{i}',f'set{i}:',
              f'XORI {128 | (1<<i)}','DELAY 2',f'got{i}:','DELAY 98']
    p += ['TEST IN HIGH 104','TEST IN HIGH 1','RX_X','ANDI 128','JXZ parity',
          'JMP bad','parity:','X_RX','RET','begin:','PIN AUX HIGH 4']
    for i,v in enumerate(b'@00RD0000000157*\r'):
        if i==14:
            p += ['NEXT']
        p += ['PAYLOAD' if i in (8,14) else f'BYTE {even7(v)}','CALL put']
    p += ['PIN AUX LOW 1','DELAY 3000']
    for i,v in enumerate(b'@00RD00'):
        p += ['CALL get',f'XORI {v}',f'JXZ field{i}','JMP bad',f'field{i}:']
    p += ['LDX 86','CRC_HI_X']  # XOR of the validated response header
    p += ['CALL get','X_CRC_HI','X_XOR_RX','CRC_HI_X','NEXT']*4
    # Decimal digit data in this profile gives 5x FCS. Check the upper
    # character, then compare 5x XOR 60 against the low ASCII digit 3x.
    p += ['CALL get','XORI 53','JXZ tens','JMP bad','tens:','CALL get',
          'X_CRC_HI','XORI 96','X_XOR_RX','JXZ fcs','JMP bad','fcs:']
    p += ['CALL get','XORI 42','JXZ star','JMP bad','star:','CALL get','XORI 13','RX_X']
    return p+bad_status()


def even7(v):
    return v | (128 if bin(v).count('1')%2 else 0)


def plc(reg,value):
    req = f'@00RD{reg:04d}0001'.encode()
    digit = f'{xor(req):02X}'.encode()[1]
    msg = b'@00RD00'+value
    answer = msg+f'{xor(msg):02X}*\r'.encode()
    seq = []
    for b in answer:
        seq += [0]+bits(even7(b),little=True)+[1,1]
    points = [(23000+104*i,b) for i,b in enumerate(seq)]
    return trial([even7(req[8]),even7(digit),0,0,0,0],b'\0'+value+b'\0',
                 req[5:9],40500,points,('out',210))


def read_plc(out,clk,aux):
    check(not any(clk) and pulses(aux)[0][0]==2,'line enable')
    start = out.index(0)
    frame = bytearray()
    for _ in range(17):
        t = out.index(0,start)
        check(t-start<104,'gap')
        group = [flat(out,p,p+104) for p in range(t,t+1144,104)]
        check(not group[0] and group[-2:]==[1,1] and sum(group[1:9])%2==0, '7E2 frame')
        frame.append(number(group[1:8],True))
        start = t+1144
    check(pulses(aux)==[(2,start+2)] and all(out[start:]),'send completion')
    check(frame[:5]==b'@00RD' and frame[5:9].isdigit() and frame[9:13]==b'0001',
          'unit, DM address and count')
    check(int(frame[13:15],16)==xor(frame[:13]) and frame[15:]==b'*\r','FCS or terminator')
    return bytes(frame[5:9])


case('Omron Host Link C-mode RD','Industrial data',1,
     'https://files.omron.eu/downloads/latest/manual/en/w336_cs1_cj1_serial_communications_boards_operation_manual_en.pdf#page=197',
     'OUT requests one DM word with host FCS at 1 MHz ÷ 104 using AUX direction, then checks IN parity, header, decimal-only 5x FCS profile and terminator, returning the four ASCII digits plus status.',
     hostlink(),read_plc,[plc(0,b'1234'),plc(5,b'9876')])


def rdm():
    # Two local demonstration UIDs. Ask the root device for its DMX start address.
    p = ['JMP begin','put:','PIN OUT LOW 32']+['SEND OUT LSB 32']*8
    p += ['PIN OUT HIGH 64','RET','get:','WAIT IN LOW 16','DELAY 13','TEST IN LOW 32']
    p += ['TAKE IN LSB 32']*8+['TEST IN HIGH 32','TEST IN HIGH 1','RET',
                               'begin:','PIN AUX HIGH 16','PIN OUT LOW 1',
                               'DELAY 1599','PIN OUT HIGH 160']
    query = bytes.fromhex('cc0118 7ff000000002 7ff000000001 00 01000000 2000f000 0000')
    for i,v in enumerate(query):
        if i in (24,25):
            p += ['NEXT']
        p += ['PAYLOAD' if i in (15,24,25) else f'BYTE {v}','CALL put']
    p += ['PIN AUX LOW 1','NEXT','DELAY 1800','WAIT IN LOW 16','DELAY 1420',
          'TEST IN LOW 1','WAIT IN HIGH 16','DELAY 90','TEST IN HIGH 1']
    header = bytes.fromhex('cc011a 7ff000000001 7ff000000002 00 00000000 2100f002')
    for i,b in enumerate(header):
        p += ['CALL get']
        p += ['X_PAYLOAD','X_XOR_RX'] if i==15 else ['X_RX',f'XORI {b}']
        p += [f'JXZ match{i}','JMP bad',f'match{i}:']
    p += ['NEXT','CALL get']*4
    return p+bad_status()


def fixture_reply(n,address):
    query = bytes.fromhex('cc01187ff0000000027ff000000001')+bytes([n])+bytes.fromhex('010000002000f000')
    header = bytes.fromhex('cc011a7ff0000000017ff000000002')+bytes([n])+bytes.fromhex('000000002100f002')
    response = header+address.to_bytes(2,'big')
    response += sum(response).to_bytes(2,'big')
    tx = bytes([n])+sum(query).to_bytes(2,'big')+bytes([n,0,0,0,0])
    wire = []
    for v in response:
        wire += [0]+bits(v,little=True)+[1,1]
    points = [(13600,0),(15200,1)]+[(15360+i*32,b) for i,b in enumerate(wire)]
    return trial(tx,bytes([0,0,0,2])+response[-4:],[n],26400,points,('out',172))


def read_rdm(out,clk,aux):
    gate = pulses(aux)
    check(len(gate)==1 and not any(clk),'line ownership')
    a,b = pulses(out,0)[0]
    check(gate[0][0]<a and 1408<=b-a<=2816,'break')
    pos = out.index(0,b)
    check(96<=pos-b<=704,'mark after break')
    msg = bytearray()
    for _ in range(26):
        t = out.index(0,pos)
        check(t-pos<=8,'transmit gap')
        group = [flat(out,k,k+32) for k in range(t,t+352,32)]
        check(not group[0] and group[9:]==[1,1],'RDM stop bits')
        msg.append(number(group[1:9],True))
        pos = t+352
    check(pos<=gate[0][1]<pos+32 and all(out[pos:]),'transmitter release')
    check(msg[:3]==bytes.fromhex('cc0118') and msg[3:9]!=msg[9:15],'length and addressing')
    check(msg[16:24]==bytes.fromhex('010000002000f000') and
          sum(msg[:-2])==int.from_bytes(msg[-2:],'big'),'GET PID and checksum')
    return bytes(msg[15:16])


case('RDM GET start address','Lighting management',8,
     'https://tsp.esta.org/tsp/documents/docs/E1-20RDM_2006.pdf#page=34',
     'At 250 kbit/s OUT and AUX send a root-device GET with host sum, IN receives a complete ACK with on-lane identity and transaction checks, and the host checks the returned address and two checksum bytes.',
     rdm(),read_rdm,[fixture_reply(31,7),fixture_reply(36,256)])


def peer_bit_errors(card, test):
    """Yield eight single-bit peer errors with the original expected receipt.

    This targets one field per exchange. A model replay must fault, return
    nonzero status, or differ at host comparison. In particular Clause 45,
    ET1100 and the RDM data field need the host check. For Manchester, invert
    both half-cells together so that parity is tested on a valid symbol.
    """
    name = card['name']
    if name.startswith('PMBus'):
        start,step = 586,20
    elif name.startswith('Clause 45'):
        start,step = 1795,16
    elif name.startswith('ET1100'):
        start,step = 402,16
    elif name.startswith('1-Wire'):
        start,step = 1564+8*210+4+5,210
    elif name.startswith('Tamagawa'):
        start,step = 285+420,20
    elif name.startswith('DNP3'):
        start,step = 5750+61*52,52
    elif name.startswith('HIPERFACE'):
        start,step = 9500+23*104,104
    elif name.startswith('DDC/CI'):
        start,step = 41890+4*155+2,16
    elif name.startswith('MIL-STD'):
        start,step = test['input'][0][0]+1290,60
    elif name.startswith('CANopen'):
        start,step = test['input'][2][0]+20*40,40
    elif name.startswith('Omron'):
        start,step = 23000+78*104,104
    elif name.startswith('RDM'):
        start,step = 15360+276*32,32
    else:
        raise ValueError('exchange card required')
    for i in range(8):
        left = start+i*step
        right = left+(35 if name.startswith('1-Wire') else step)
        events = dict(test['input'])
        current = last = 1
        damaged = []
        for t in sorted(set(events)|{left,right}):
            current = events.get(t,current)
            level = current ^ int(left<=t<right)
            if level!=last:
                damaged.append((t,level))
            last = level
        yield dict(test,input=damaged)
