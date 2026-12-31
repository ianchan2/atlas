"""Complete digital transactions with synthetic responders.

OUT idles high. CLK and AUX idle low. A high on a shared data output
means release through an assumed external buffer, while IN supplies the
scripted peer level. No memory, sensor or analog device is attached.
"""
CASES = []


def case(name, family, mhz, url, scope, body, decode, *tests, wide=False):
    CASES.append(dict(name=name, family=family, clock=mhz, url=url, scope=scope,
                      wide=wide, asm='\n'.join(body+['HALT']), decode=decode, trials=list(tests)))


def trial(tx, count, damage, expected, incoming=(), rx=None):
    row = dict(tx=bytes(tx), ticks=count, expected=bytes(expected),
               damage=damage, input=list(incoming))
    if rx is not None:
        row['rx'] = bytes(rx)
    return row


def check(ok, why):
    if not ok:
        raise ValueError(why)


def edges(signal):
    return [i for i in range(1,len(signal)) if signal[i]!=signal[i-1]]


def flat(pin,a,b):
    check(0<=a<b<=len(pin) and pin.count(pin[a],a,b)==b-a,'short or unstable cell')
    return pin[a]


def bitlist(payload, lsb=False):
    order = range(8) if lsb else range(7,-1,-1)
    return [(v>>i)&1 for v in payload for i in order]


def number(bits):
    v = 0
    for b in bits:
        v = 2*v+b
    return v


def octets(bits, lsb=False):
    check(len(bits)%8==0,'partial octet')
    return bytes(number(bits[i:i+8][::-1] if lsb else bits[i:i+8]) for i in range(0,len(bits),8))


def pulses(out,n):
    e = edges(out)
    check(out[0] and out[-1] and len(e)==2*n,'pulse count')
    return e[::2], [b-a for a,b in zip(e[::2],e[1::2])]


def sinks(starts,bits,duration):
    return [(a+j,v) for a,x in zip(starts,bits) if not x for j,v in ((0,0),(duration,1))]


def crc(data,width,poly,seed):
    register = seed
    for bit in bitlist(data):
        feedback = (register>>(width-1))^bit
        register = (register<<1)&((1<<width)-1)
        if feedback:
            register ^= poly
    return register


def checkbyte():
    return ['X_RX']+[f'CRCP {i}' for i in range(7,-1,-1)]


# High-speed SI/O. Each read pulse lasts 1 us. The input at the sample
# instruction reflects the line 1.5 us after its falling edge.
def read_at21(out,clk,aux):
    start,width = pulses(out,36)
    gaps = [b-a for a,b in zip(start,start[1:])]
    check(start[0]>=1200 and len(out)-start[-1]>=1208,'start or stop gap')
    check(gaps[17]>=1200 and all(128<=d<=140 for i,d in enumerate(gaps) if i!=17),
          'random read restart or frame')
    check(all(w in (8,64) for w in width),'SI/O duty')
    check(all(width[i]==8 for i in (8,17,*range(26,36))), 'ACK, read strobe or NACK')
    data = octets([int(width[base+i]==8) for base in (0,9,18) for i in range(8)])
    check(data[0]==0xa0 and data[1]<128 and data[2]==0xa1, 'opcode or address')
    return data[1:2]


def at21_trial(address,value):
    # Start command after JMP, idle, BYTE and CALL. One octet plus ACK
    # occupies nine 128-clock bit frames, followed by a two-cycle RET.
    starts = [1505,2662,5319]
    ack = [t+1024 for t in starts]
    first = starts[-1]+1154
    peer = sinks(ack,[0]*3,32) + sinks(range(first,first+1024,128),bitlist([value]),32)
    return trial([address],9400,('out',1510),[address],peer,[value])


case('AT21CS01 random byte read','Single-wire memory',8,
     'https://ww1.microchip.com/downloads/aemDocuments/documents/MPD/ProductDocuments/DataSheets/AT21CS01-AT21CS11-1-Kbit-Serial-EEPROM-Data-Sheet-DS20005857.pdf',
     'After assumed discovery, OUT writes the pointer then restarts for a high-speed SI/O read, checking three ACKs on IN and returning the byte before NACK and stop.',
     ['JMP start','send:','PIN OUT LOW 8','SEND OUT MSB 56','PIN OUT HIGH 62','LOOP 8 send',
      'DELAY 1','PIN OUT LOW 8','PIN OUT HIGH 6','TEST IN LOW 1','DELAY 113','RET',
      'start:','DELAY 1500','BYTE 160','CALL send','PAYLOAD','CALL send',
      'DELAY 1500','BYTE 161','CALL send','get:','PIN OUT LOW 8','PIN OUT HIGH 6',
      'TAKE IN MSB 1','DELAY 111','LOOP 8 get','DELAY 1','PIN OUT LOW 8',
      'PIN OUT HIGH 128','DELAY 1450'],
     read_at21, at21_trial(0x2b,0x76), at21_trial(0x74,0xa3))


def read_pio(out,clk,aux):
    start,width = pulses(out,50)
    check(width[0]==width[-1]==500 and start[1]-start[0]>=980,'reset and recovery')
    check(all(72<=b-a<=84 for a,b in zip(start[1:],start[2:])), '1-Wire slot length')
    check(set(width[1:33])<={6,65} and width[33:-1]==[4]*16, 'read or write slot')
    frame = octets([int(w==6) for w in width[1:33]],True)
    check(frame[:2]==b'\xcc\x5a' and frame[2]^frame[3]==255,'channel write complement')
    return frame[2:3]


def pio_trial(latch,pins):
    first = 1012 + 4*580 + 4
    peer = [(542,0),(662,1)]
    for i,b in enumerate((0xaa,pins)):
        peer += sinks(range(first+i*580,first+i*580+576,72),bitlist([b],True),34)
    peer += [(5024,0),(5144,1)]
    return trial([latch,0],5700,('out',217),[latch],peer,[0xaa,pins])


case('DS2408 Channel Access Write','Single-wire peripheral',1,
     'https://www.analog.com/media/en/technical-documentation/data-sheets/ds2408.pdf#page=14',
     'On a single-drop fixture OUT sends reset, Skip ROM, write data and its computed complement, samples presence, confirmation and pin state on IN, then terminates with reset.',
     ['JMP start','send:','PIN OUT LOW 6','SEND OUT LSB 59','PIN OUT HIGH 5','LOOP 8 send','RET',
      'get:','PIN OUT LOW 4','PIN OUT HIGH 8','TAKE IN LSB 1','DELAY 57','LOOP 8 get','RET',
      'start:','DELAY 10','PIN OUT LOW 250','DELAY 250','PIN OUT HIGH 70','TEST IN LOW 120',
      'TEST IN HIGH 1','DELAY 309','BYTE 204','CALL send','BYTE 90','CALL send',
      'PAYLOAD','CALL send','X_PAYLOAD','XORI 255','TX_X','CALL send',
      'CALL get','NEXT','CALL get','PIN OUT LOW 250','DELAY 250','PIN OUT HIGH 70',
      'TEST IN LOW 120','TEST IN HIGH 1','DELAY 309'],
     read_pio,pio_trial(0x53,0x51),pio_trial(0xac,0x8c))


# Shared I²C timing at 2 MHz. CLK is inverted SCL and OUT is SDA sink intent.
# Control edges occur only while the clock is physically high. An extra rise
# after nine clocks per byte prepares each STOP or repeated START.
def i2c_reader(out,clk,aux):
    check(not any(aux),'spare line changed')
    check(out[0] and not clk[0] and out[-1] and not clk[-1],'bus idle')
    c = edges(clk)
    d = [k for k in edges(out) if not clk[k]]
    check(d and not out[d[0]] and out[d[-1]] and c[0]>d[0] and c[-1]<d[-1],
          'start and stop')
    frames = []
    for a,b in zip(d,d[1:]):
        e = [k for k in c if a<k<b]
        if out[a]:
            check(not e and not out[b] and b-a>=10,'bus-free gap')
            continue
        check(len(e)>=20 and len(e)%18==2 and e[0]-a>=10 and b-e[-1]>=8,'byte clocks')
        check(all(y-x>=9 for x,y in zip(e,e[1:])), 'SCL pulse width')
        bits = [flat(out,r-5,f) for r,f in zip(e[1::2],e[2::2])]
        frames.append(([number(bits[i:i+8]) for i in range(0,len(bits),9)],
                       bits[8::9],bool(out[b]),a,b))
    return frames


START = ['PIN OUT LOW 12','PIN CLK HIGH 4']
STOP = ['PIN OUT LOW 8','PIN CLK LOW 10','PIN OUT HIGH 12']
RESTART = ['PIN OUT HIGH 8','PIN CLK LOW 10']+START
PUT = ['put:','SEND OUT MSB 8','PIN CLK LOW 10','PIN CLK HIGH 4','LOOP 8 put',
       'PIN OUT HIGH 8','PIN CLK LOW 6','TEST IN LOW 4','PIN CLK HIGH 6','RET']
GET = ['get:','PIN OUT HIGH 8','PIN CLK LOW 6','TAKE IN MSB 4','PIN CLK HIGH 4',
       'LOOP 8 get','RET']


def finish_read(last):
    return ['PIN OUT '+('HIGH' if last else 'LOW')+' 8','PIN CLK LOW 10','PIN CLK HIGH 6']


def reply_octet(start,v):
    return sinks(range(start+2,start+194,24),bitlist([v]),20)


def ack_strobes(starts):
    return sinks([k+194 for k in starts],[0]*len(starts),20)


def sht():
    code = (['JMP start'] + PUT + GET + ['start:','DELAY 30'] + START +
            ['PAYLOAD','CALL put','BYTE 36','CALL put','BYTE 22','CALL put'] +
            STOP + ['DELAY 4096','DELAY 4096','DELAY 808'] + START +
            ['X_PAYLOAD','ADDI 1','TX_X','CALL put'])
    # Preserve the four data bytes. In place of each received CRC, return
    # calculated XOR received so any nonzero syndrome survives the host POP.
    for i in range(6):
        if i%3==0:
            code += ['RESET_CODEC','LDX 49','POLY_HI_X','LDX 255','CRC_HI_X']
        code += ['CALL get'] + finish_read(i==5)
        code += checkbyte() if i%3!=2 else ['X_CRC_HI','X_XOR_RX','RX_X']
        if i!=5:
            code.append('NEXT')
    return code + STOP


def read_sht(out,clk,aux):
    parts = i2c_reader(out,clk,aux)
    check(len(parts)==2,'measurement and read')
    (a,ack,stop,_,end),(b,resp,closed,begin,_) = parts
    check(a in ([136,36,22],[138,36,22]) and ack==[1]*3 and stop,'single-shot address')
    check(begin-end>=8000 and b==[a[0]+1]+[255]*6 and closed, 'read delay or data release')
    check(resp==[1,0,0,0,0,0,1], 'read ACK and final NACK')
    return bytes(a)


def sht_trial(address,temp,rh):
    peer = ack_strobes([48,268,488,9756])
    k = 9976
    for word in (temp,rh):
        pair = word.to_bytes(2,'big')
        k += 5
        for i,v in enumerate(pair+bytes([crc(pair,8,0x31,255)])):
            peer += reply_octet(k,v)
            k += 229 if i!=2 else 223
    return trial([address]+[0]*5,11600,('clk',66),[address,36,22],peer,
                 temp.to_bytes(2,'big')+b'\0'+rh.to_bytes(2,'big')+b'\0')


case('SHT3xA single shot with CRC','Environmental sensor',2,
     'https://sensirion.com/en/media/documents/6F2E4D12/65D612C4/HT_Datasheet_SHT3xA_DIS.pdf#page=10',
     'OUT and inverted CLK request a low-repeatability measurement without stretching, then IN returns temperature and humidity with separate on-lane CRC-8 syndromes.',
     sht(),read_sht,sht_trial(136,0x6550,0x79e2),sht_trial(138,0x689a,0xb24e),wide=True)


def read_fram(out,clk,aux):
    p = i2c_reader(out,clk,aux)
    check(len(p)==2,'ID request length')
    (a,ack,closed,_,_),(b,reply,end,_,_) = p
    check(len(a)==2 and a[0]==248 and a[1]&0xf1==0xa0 and ack==[1,1] and not closed,
          'reserved address or restart')
    check(b==[249,255,255,255] and reply==[1,0,0,1] and end,'ID readout')
    return bytes([a[1]>>1])


def fram_trial(addr):
    peer = ack_strobes([48,268,522])
    ident = bytes.fromhex('00 a3 58')
    for i,v in enumerate(ident):
        peer += reply_octet(742+220*i,v)
    return trial([addr*2,0,0],1500,('clk',71),[addr],peer,ident)


case('MB85RC64TA reserved ID read','Ferroelectric memory',2,
     'https://www.fujitsu.com/ae/Images/MB85RC64TA-DS501-00044-3v0-E_tcm80-3291842.pdf#page=13',
     'OUT and inverted CLK select either target through the reserved F8 address, restart with F9 and collect the fixed 24-bit manufacturer and product ID on IN through final NACK and stop.',
     ['JMP start']+PUT+GET+['start:','DELAY 30']+START+
     ['BYTE 248','CALL put','PAYLOAD','CALL put']+RESTART+
     ['BYTE 249','CALL put','CALL get']+finish_read(False)+['NEXT','CALL get']+
     finish_read(False)+['NEXT','CALL get']+finish_read(True)+STOP,
     read_fram,fram_trial(0x50),fram_trial(0x53),wide=True)


def read_page(out,clk,aux):
    parts = i2c_reader(out,clk,aux)
    cmd,release,end,_,_ = parts[0]
    check(len(cmd)==5 and cmd[0]==160 and cmd[1]<32 and cmd[2]%32!=31,'page address')
    check(release==[1]*5 and end and 1<len(parts)<=9, 'page transfer or polling')
    for data,ack,end,_,_ in parts[1:]:
        check(data==[160] and ack==[1] and end,'ACK polling address')
    return bytes(cmd[1:])


def page_trial(payload,busy):
    # Four queued bytes supply the two address and two data bytes.
    peer = ack_strobes([48,268,489,710,931])
    # Polling starts after STOP. Only the final attempt is acknowledged.
    peer += ack_strobes([1197 + busy*268])
    return trial(payload,3600,('clk',71),payload,peer,[0,0,0,2*((1<<busy)-1)])


case('24LC64 page write with ACK polling','Serial EEPROM',2,
     'https://ww1.microchip.com/downloads/aemDocuments/documents/MPD/ProductDocuments/DataSheets/24AA64-24FC64-24LC64-64-Kbit-I2C-Serial-EEPROM-DS20001189.pdf#page=11',
     'OUT and inverted CLK issue an in-page two-byte write then retry the device address until IN acknowledges, returning the NACK history within an eight-attempt limit.',
     ['JMP start']+PUT+['start:','DELAY 30']+START+['BYTE 160','CALL put']+
     ['PAYLOAD','CALL put','NEXT']*3+['PAYLOAD','CALL put']+STOP+
     ['poll:']+START+['BYTE 160','DELAY 2']+
     ['SEND OUT MSB 8','PIN CLK LOW 10','PIN CLK HIGH 6']*7+
     ['SEND OUT MSB 8','PIN CLK LOW 10','PIN CLK HIGH 5','PIN OUT HIGH 8','PIN CLK LOW 6','TAKE IN MSB 4',
     'PIN CLK HIGH 6']+STOP+['J1 again','JMP done','again:','LOOP 8 poll','TEST IN LOW 1','done:'],
     read_page,page_trial(bytes.fromhex('02 18 36 a2'),1),page_trial(bytes.fromhex('19 d2 81 72'),3),wide=True)


def windows(out,clk,data,counts,high=10):
    # Returns one byte stream per active-low select interval. Check idle and
    # direction as well as the data around every sample.
    ce,times = edges(out),edges(clk)
    check(out[0] and out[-1] and not clk[0] and not clk[-1] and len(ce)==2*len(counts),
          'select framing')
    check(len(times)==16*sum(counts),'clock count')
    answer = []
    for a,b,n in zip(ce[::2],ce[1::2],counts):
        e = [k for k in times if a<k<b]
        check(len(e)==n*16 and e[0]-a>=10 and b-e[-1]>=8,'select window')
        bits = []
        for i,(r,f) in enumerate(zip(e[::2],e[1::2])):
            check(f-r==high and (not i or r-e[i*2-1]>=8),'clock shape')
            bits.append(flat(data,r-5,f+2))
        answer.append(octets(bits))
    return answer


# At 16 MHz, directions change on rising clock edges. Sample the return
# at the falling edge allowing two clocks for the input synchronizer.
MODE1 = ['byte:','SEND AUX MSB 8','PIN CLK HIGH 8','PIN CLK LOW 2',
         'TAKE IN MSB 4','LOOP 8 byte','RET']


def m1_reply(t,data):
    return sinks(range(t+10,t+202,24),bitlist([data]),12)


def read_angle(out,clk,aux):
    command,nop = windows(out,clk,aux,[2,2],8)
    word = int.from_bytes(command,'big')
    check(bin(word).count("1")%2==0 and word&0x7fff in (0x7ffe,0x7fff) and nop==bytes(2),
          'read parity, register or NOP')
    check(edges(out)[2]-edges(out)[1]>=8,'deselect interval')
    return command


def angle_trial(cmd,raw):
    answer = ((bin(raw).count("1")%2<<15)|raw).to_bytes(2,'big')
    # Initial NOP response is scripted as zero.
    peer = m1_reply(55,0)+m1_reply(252,0)+m1_reply(489,answer[0])+m1_reply(686,answer[1])
    return trial(cmd+b'\0\0',970,('clk',91),cmd,peer,bytes(2)+answer)


case('AS5048A pipelined encoder read','Magnetic encoder',16,
     'https://look.ams-osram.com/m/d6b55afbdfe4b3d0/original/AS5048_UG000223_1-00.pdf#page=10',
     'OUT and CLK frame an AUX read followed by NOP, returning both 16-bit IN responses for host parity checks with a preceding NOP assumed.',
     ['JMP start']+MODE1+['start:','DELAY 30','PIN OUT LOW 20','PAYLOAD','CALL byte',
     'NEXT','PAYLOAD','CALL byte','PIN OUT HIGH 20','NEXT','PIN OUT LOW 20',
     'BYTE 0','CALL byte','NEXT','BYTE 0','CALL byte','DELAY 12','PIN OUT HIGH 24'],
     read_angle, angle_trial(b'\x7f\xfe',0x1389),angle_trial(b'\xff\xff',0x2941),wide=True)


def read_hall(out,clk,aux):
    cmd, = windows(out,clk,aux,[4],8)
    check(cmd[0] in (0x89,0x8a) and cmd[1:3]==bytes(2) and cmd[3]<16,'axis read')
    check(crc(cmd[:3]+b'\0',4,3,15)==cmd[3], 'SDI CRC')
    return cmd


def hall():
    code = ['JMP start']+MODE1+['start:','DELAY 30','LDX 48','POLY_HI_X',
            'LDX 240','CRC_HI_X','PIN OUT LOW 20']
    for i in range(4):
        code += ['PAYLOAD','CALL byte','X_RX']
        if i==3:
            code += ['ANDI 240']
        code += [f'CRCP {j}' for j in range(7,-1,-1)]+['NEXT']
    return code+['PIN OUT HIGH 16','X_CRC_HI','RX_X']


def hall_trial(axis,value):
    def protected(data):
        return data+bytes([crc(data+b'\0',4,3,15)])
    command = protected(bytes([0x80|axis,0,0]))
    response = protected(bytes([0])+value.to_bytes(2,'big'))
    peer = []
    for i,v in enumerate(response):
        peer += m1_reply(59+206*i,v)
    return trial(command+b'\0',970,('aux',64),command,peer,response+bytes([response[-1]<<4]))


case('TMAG5170 bilateral CRC read','Magnetic sensor',16,
     'https://www.ti.com/lit/ds/symlink/tmag5170.pdf#page=31',
     'OUT and CLK frame a regular X or Y read on AUX, returning all four IN bytes and the independently computed CRC-4 in the next high nibble for comparison.',
     hall(),read_hall,hall_trial(9,0x1420),hall_trial(10,0xf810),wide=True)


def group_read():
    # With inverted CLK the falling edge launches and the rising edge samples.
    code = ['JMP start','byte:','PIN CLK HIGH 2','SEND AUX MSB 8','PIN CLK LOW 2',
            'TAKE IN MSB 10','LOOP 8 byte','RET','start:','DELAY 30','LDX 139',
            'POLY_HI_X','LDX 50','POLY_LO_X','LDX 32','CRC_LO_X','PIN OUT LOW 24',
            'BYTE 0','CALL byte','X_PAYLOAD','XORI 4','JXZ first',
            'BYTE 6','CALL byte','BYTE 154','CALL byte','BYTE 148','CALL byte',
            'JMP read','first:','BYTE 4','CALL byte','BYTE 7','CALL byte','BYTE 194','CALL byte',
            'DELAY 1','read:']
    for j in range(8):
        code += ['BYTE 255','CALL byte']
        if j<6:
            code += checkbyte()
        else:
            code += ['X_CRC_HI' if j==6 else 'X_CRC_LO','X_XOR_RX','RX_X']
        if j!=7:
            code += ['NEXT']
    return code + ['DELAY 20','PIN OUT HIGH 20']


def read_group(out,clk,aux):
    e = edges(clk)
    cs = edges(out)
    check(out[0] and not clk[0] and len(e)==192 and len(cs)==2 and e[0]-cs[0]>=16
          and cs[1]-e[-1]>=13,'group select')
    bits = []
    for j,(a,b) in enumerate(zip(e[::2],e[1::2])):
        check(b-a==10 and (not j or a-e[2*j-1]>=12),'inverted SCK')
        bits.append(flat(aux,b-7,b+6))
    cmd = octets(bits)
    check(cmd[0]==0 and cmd[1] in (4,6) and cmd[4:]==b'\xff'*8,'register group')
    check(2*crc(cmd[:2],15,0x4599,16)==int.from_bytes(cmd[2:4],'big'),'command PEC')
    return cmd[:2]


def group_trial(register,values):
    data = b''.join(v.to_bytes(2,'little') for v in values)
    result = data+(2*crc(data,15,0x4599,16)).to_bytes(2,'big')
    peer = []
    for i,v in enumerate(result):
        k = 854+206*i
        peer += sinks(range(k+2,k+194,24),bitlist([v]),18)
    return trial([register]+[0]*7,2600,('clk',115),[0,register],peer,data+b'\0\0')


case('LTC6811 cell register group','Measurement framing',16,
     'https://www.analog.com/media/en/technical-documentation/data-sheets/ltc6811-1-6811-2.pdf#page=59',
     'An awake single-device fixture reads group A or B with OUT select, inverted CLK and AUX command PEC, returning three IN words and two on-lane PEC-15 syndrome bytes.',
     group_read(),read_group,group_trial(4,[35122,36819,37040]),
     group_trial(6,[33978,35702,36316]),wide=True)


def read_x24(out,clk,aux):
    enable,e = edges(aux),edges(clk)
    check(not aux[0] and not clk[0] and out[0] and len(enable)==2 and len(e)==48,
          'NOVRAM frame')
    check(e[0]-enable[0]>=12 and enable[1]-e[-1]>=8,'enable timing')
    check(all(b-a>=8 for a,b in zip(e,e[1:])), 'serial clock')
    command = number([flat(out,k-6,k+9) for k in e[:16:2]])
    check(command&0x86==0x86 and all(out[e[16]:]),'RAM read or release')
    return bytes([(command>>3)&15])


def x24_trial(address,value):
    # Read bit 0 is valid after clock 8 falls. The later bits start
    # after the preceding rising edge. Sample before each subsequent rise.
    peer = sinks(range(231,231+16*24,24),bitlist(value,True),19)
    return trial([0x86|(address<<3),0],680,('clk',90),[address],peer,value)


case('X24C44 NOVRAM word read','Serial memory',4,
     'https://www.rxelectronics.com/datasheet/69/X24C44P.pdf#page=3',
     'AUX enables the RAM read on OUT, with CLK falling edge eight launching the first IN bit and subsequent rising edges advancing the 16-bit response, excluding EEPROM recall.',
     ['DELAY 24','PIN AUX HIGH 12','PAYLOAD','cmd:','SEND OUT MSB 8',
      'PIN CLK HIGH 8','PIN CLK LOW 6','LOOP 8 cmd','PIN OUT HIGH 12',
      'low:','TAKE IN LSB 2','PIN CLK HIGH 8','PIN CLK LOW 12','LOOP 8 low','NEXT',
      'high:','TAKE IN LSB 2','PIN CLK HIGH 8','PIN CLK LOW 12','LOOP 8 high',
      'PIN AUX LOW 12'],
     read_x24,x24_trial(3,b'\xac\x58'),x24_trial(13,b'\x41\xeb'),wide=True)


def read_ds(out,clk,aux):
    enable,e = edges(aux),edges(clk)
    check(out[0] and not clk[0] and not aux[0] and len(enable)==4 and len(e)==68,'three-wire selects')
    check(enable[2]-enable[1]>=10000,'nonvolatile wait')
    check(all(b-a>=10 for a,b in zip(e,e[1:])), 'inverted clock')
    bits = []
    for i in (0,1):
        a,b = enable[i*2:i*2+2]
        group = e[34*i:34*i+34]
        check(group[0]>a and b-group[-1]>=8,'RST window')
        bits.append([flat(out,k-6,k+7) for k in group[1::2]])
    write,read = bits
    check(number(write[7::-1])==1 and number(read[7::-1])==0xa1 and all(read[8:]),
          'TH command or turnaround')
    return number(write[:7:-1]).to_bytes(2,'little')


def ds_trial(raw):
    low,sign = raw&255,int(raw<0)
    incoming = sinks(range(12981,12981+216,24),bitlist([low],True)+[sign],20)
    return trial([low,0],13400,('clk',170),[low,sign],incoming,[low,sign])


case('DS1620 threshold write and readback','Digital thermometer',1,
     'https://www.analog.com/media/en/technical-documentation/data-sheets/DS1620.pdf#page=6',
     'With AUX reset and inverted CLK, OUT writes a sign-extended eight-bit test threshold, waits over 10 ms and reads all nine TH bits on IN without modeling storage or alarms.',
     ['JMP start','send:','PIN CLK HIGH 4','SEND OUT LSB 8','PIN CLK LOW 10','LOOP 8 send',
      'RET','start:','DELAY 30','PIN AUX HIGH 12','BYTE 1','CALL send','PAYLOAD','CALL send',
      'PAYLOAD','PIN CLK HIGH 4','SEND OUT MSB 8','PIN CLK LOW 12','PIN AUX LOW 12',
      'DELAY 4096','DELAY 4096','DELAY 4096','PIN AUX HIGH 12','BYTE 161','CALL send',
      'PIN OUT HIGH 12','low:','PIN CLK HIGH 12','TAKE IN LSB 2','PIN CLK LOW 8',
      'LOOP 8 low','NEXT','PIN CLK HIGH 12','TAKE IN MSB 2','PIN CLK LOW 12','PIN AUX LOW 20'],
     read_ds,ds_trial(58),ds_trial(-25),wide=True)


def flash():
    # Simulated erased and writable fixture. Address 0x000100. The second
    # AAI frame advances internally and therefore omits the address.
    code = ['JMP main','byte:','SEND AUX MSB 8','PIN CLK HIGH 2','TAKE IN MSB 8',
            'PIN CLK LOW 4','LOOP 8 byte','RET','main:','DELAY 30']
    for seq in ((6,), (173,0,1,0,None,None), (173,None,None), (4,), (3,0,1,0,255,255,255,255)):
        code += ['PIN OUT LOW 20']
        for i,v in enumerate(seq):
            code += ['PAYLOAD' if v is None else f'BYTE {v}','CALL byte']
            if v is None or (seq[0]==3 and 4<=i<7):
                code += ['NEXT']
        code += ['DELAY 10','PIN OUT HIGH 20']
        if seq[0]==173:
            code += ['DELAY 640']
    return code


def read_flash(out,clk,aux):
    enable,first,second,disable,fetch = windows(out,clk,aux,[1,6,3,1,8])
    s = edges(out)
    check(s[4]-s[3]>=640 and s[6]-s[5]>=640, 'word programming delay')
    check(enable==b'\x06' and disable==b'\x04' and first[0]==second[0]==173, 'AAI order')
    check(first[3]&1==0 and fetch[:4]==b'\x03'+first[1:4] and fetch[4:]==b'\xff'*4,
          'aligned readback')
    return first[4:]+second[1:]


def flash_trial(data):
    peer = []
    for i,v in enumerate(data):
        k = 4479+197*i
        peer += sinks(range(k,k+192,24),bitlist([v]),20)
    return trial(data+bytes(4),5400,('out',127),data,peer,b'\xff'*4+data)


case('SST25VF016B AAI word pair','Serial flash',16,
     'https://www.microchip.com/content/dam/mchp/documents/OTH/ProductDocuments/DataSheets/Datasheet_S71271.pdf#page=12',
     'OUT, CLK and AUX frame write enable, two auto-increment words, disable and a four-byte IN readback on a simulated pre-erased region, using fixed waits and host comparison.',
     flash(),read_flash,flash_trial(bytes.fromhex('20 bf 4e d2')),flash_trial(bytes.fromhex('92 47 03 68')),wide=True)


# 104 clocks per bit. The ideal bench clocks give +0.16% at both
# 9,600 and 115,200 bit/s. Short gaps between characters are permitted.
UART = ['JMP start','send:','PIN OUT LOW 104','shift:','SEND OUT LSB 102',
        'LOOP 8 shift','DELAY 1','PIN OUT HIGH 104','RET','start:']


def stimulus(start,data):
    changes = []
    old = 1
    for v in data:
        for bit in [0]+bitlist([v],True)+[1]:
            if bit!=old:
                changes.append((start,bit))
                old = bit
            start += 104
    return changes


def characters(out):
    check(out[0] and out[-1], 'UART idle')
    k = 1
    result = []
    while True:
        k = out.find(b'\0',k)
        if k<0:
            break
        check(k+1040<=len(out) and not flat(out,k,k+104) and flat(out,k+936,k+1040),
              'character framing')
        bits = [flat(out,k+j*104,k+(j+1)*104) for j in range(1,9)]
        result.append(number(bits[::-1]))
        k += 1040
    return bytes(result)


def get_octet(fixed=None):
    ops = ['WAIT IN LOW 64','DELAY 51','TEST IN LOW 104']
    if fixed is None:
        ops += ['TAKE IN LSB 104']*8
    else:
        for bit in bitlist([fixed],True):
            ops.append('TEST IN '+('HIGH' if bit else 'LOW')+' 104')
    return ops + ['TEST IN HIGH 1']


def put_bytes(data):
    return [word for v in data for word in (f'BYTE {v}','CALL send')]


def read_tmp(out,clk,aux):
    request = characters(out)
    check(len(request)==3 and request[0]==0x55 and request[2]==0xa0,'calibration or pointer')
    check(request[1]&7==2 and request[1]>>3,'individual read')
    return bytes([request[1]>>3])


def tmp_trial(address,value):
    # A 14-bit signed conversion is followed by two clear status bits.
    response = (value*4).to_bytes(2,'little',signed=True)
    return trial([(address<<3)|2,0],5500,('out',93),[address],
                 stimulus(3250,response),response)


case('TMP107 individual temperature read','Daisy-chain temperature',2,
     'https://www.ti.com/lit/ds/symlink/tmp107.pdf#page=19',
     'On an already addressed chain, OUT sends calibration, individual read and temperature pointer at nominal 19.2 kbaud before IN supplies both register bytes LSB first.',
     UART+['DELAY 30']+put_bytes([85])+['PAYLOAD','CALL send']+
     put_bytes([160])+get_octet()+['NEXT']+get_octet(),
     read_tmp,tmp_trial(2,1600),tmp_trial(11,-384))


def dust_response():
    # A broadcast query has twelve reserved zero octets and checksum 02.
    code = UART + get_octet(0xaa)+get_octet(0xb4)+get_octet(4)
    code += ['reserved:']+get_octet(0)+['LOOP 12 reserved']
    for v in (255,255,2,171):
        code += get_octet(v)
    return (code + ['DELAY 1000'] + put_bytes([0xaa,0xc0]) +
            ['body:','PAYLOAD','CALL send','JLAST done','NEXT','JMP body','done:'] +
            put_bytes([0xab]))


def read_dust(out,clk,aux):
    data = characters(out)
    check(len(data)==10 and data[:2]==b'\xaa\xc0' and data[-1]==0xab,'measurement reply')
    check(sum(data[2:8])&255==data[8],'SDS011 sum')
    a,b = (int.from_bytes(data[j:j+2],'little') for j in (2,4))
    check(0<=a<=b<=9999,'synthetic concentration range')
    return data[2:8]


def dust_trial(fine,coarse,station):
    query = bytes([170,180,4]+[0]*12+[255,255,2,171])
    data = fine.to_bytes(2,'little')+coarse.to_bytes(2,'little')+station
    return trial(data+bytes([sum(data)&255]),32000,('out',21065),data,stimulus(50,query))


case('SDS011 particulate query reply','Particulate sensor',1,
     'https://www.tinytronics.nl/product_files/001548_SDS011-protocol-V1.3%20%281%29.pdf#page=4',
     'All 19 bytes of a broadcast query on IN gate a 9,600 bit/s OUT report with synthetic PM2.5, PM10, station and host-supplied sum, excluding optical acquisition.',
     dust_response(),read_dust,dust_trial(93,206,b'\x3a\x14'),dust_trial(428,997,b'\x4d\x1f'))


def shdlc():
    code = UART[:]
    # Require the complete escaped interval read, including its checksum.
    for v in (126,0,128,1,0,125,94,126):
        code += get_octet(v)
    code += ['DELAY 1400'] + put_bytes([126,0,128,0,4]) + ['body:']
    for v in (126,125,17,19):
        code += ['X_PAYLOAD',f'XORI {v}','JXZ escape']
    return (code+['PAYLOAD','JMP emit','escape:','BYTE 125','CALL send',
                  'X_PAYLOAD','XORI 32','TX_X','emit:','CALL send',
                  'JLAST end','NEXT','JMP body','end:']+put_bytes([126]))


def read_shdlc(out,clk,aux):
    encoded = characters(out)
    check(len(encoded)>=11 and encoded[0]==encoded[-1]==126,'SHDLC flags')
    data = []
    special = False
    for v in encoded[1:-1]:
        if special:
            check(v in (94,93,49,51),'invalid escape')
            data.append(v^32)
            special = False
        elif v==125:
            special = True
        else:
            check(v not in (126,17,19),'unescaped symbol')
            data.append(v)
    check(not special and len(data)==9 and data[:4]==[0,128,0,4],'status or length')
    check(sum(data)&255==255,'SHDLC checksum')
    return bytes(data[4:8])


def sh_trial(seconds):
    request = bytes.fromhex('7e 00 80 01 00 7d 5e 7e')
    payload = seconds.to_bytes(4,'big')
    return trial(payload+bytes([(255-132-sum(payload))&255]),27000,
                 ('out',9960),payload,stimulus(50,request))


case('SPS30 SHDLC interval read','Particulate sensor',12,
     'https://sensirion.com/en/media/documents/8600FF88/64A3B8D6/Sensirion_PM_Sensors_Datasheet_SPS30.pdf#page=13',
     'An escaped interval request on IN gates a 115,200 bit/s OUT response, with a simulated four-byte setting and host checksum escaped by firmware and independently decoded.',
     shdlc(),read_shdlc,sh_trial(0x17e11),sh_trial(0x2137d))


def swif():
    # Inverted OUT. Three idle symbols train the receiver. The 0 tag
    # selects the sixteen-bit data register. The parity symbols follow.
    code = ['DELAY 36'] + ['PIN OUT LOW 50','PIN OUT HIGH 50']*3
    code += ['PIN OUT LOW 25','PIN OUT HIGH 72']
    for i,n in enumerate((8,8,2)):
        if i:
            code.append('NEXT')
        code += ['X_PAYLOAD','XORI 255','TX_X']
        for j in range(n):
            gap = 21 if j==n-1 and i<2 else 25
            code += ['PIN OUT LOW 25','SEND OUT MSB 50',f'PIN OUT HIGH {gap}']
    return code + ['PIN OUT LOW 50','PIN OUT HIGH 50']*2


def read_swif(out,clk,aux):
    starts,width = pulses(out,24)
    check(all(b-a==100 for a,b in zip(starts,starts[1:])), 'symbol duration')
    check(width[:4]==[50,50,50,25] and width[-2:]==[50,50], 'idle, tag or delimiter')
    check(set(width[4:-2])<={25,75}, 'invalid duty ratio')
    bits = [int(w==75) for w in width[4:-2]]
    check((sum(bits[:8])+bits[16])%2 and (sum(bits[8:16])+bits[17])%2, 'slice parity')
    return octets(bits[:16])


def sw_trial(hi,lo):
    p = ((bin(hi).count("1")+1)%2)*128+((bin(lo).count("1")+1)%2)*64
    return trial([hi,lo,p],2500,('out',912),[hi,lo])


case('DAC161P997 SWIF data frame','Single-wire converter',1,
     'https://www.ti.com/lit/ds/symlink/dac161p997.pdf#page=13',
     'Inverted OUT sends a 10 ksymbol/s data-register update with idle symbols, tag, 16-bit code and two host parity symbols, omitting optional acknowledgement and analog output.',
     swif(),read_swif,sw_trial(0x57,0x99),sw_trial(0x6c,0x73))
