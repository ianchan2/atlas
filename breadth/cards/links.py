"""Short digital link transactions. All line transceivers remain external."""

from zlib import crc32

CASES = []


def add(name, family, clock, url, scope, asm, decode, trials, wide=False):
    CASES.append(dict(name=name, family=family, clock=clock, url=url, scope=scope,
                      asm='\n'.join(asm+['HALT']), decode=decode, trials=trials, wide=wide))


def job(tx, result, ticks, damage, **kw):
    return dict(tx=bytes.fromhex(tx), expected=bytes.fromhex(result), ticks=ticks,
                damage=damage, **kw)


def check(ok, why):
    if not ok:
        raise ValueError(why)


def stable(line, a, b):
    check(0 <= a < b <= len(line) and line.count(line[a],a,b)==b-a, 'duration or glitch')
    return line[a]


def field(line, a, width, n):
    return [stable(line,t,t+width) for t in range(a,a+n*width,width)]


def value(bits, lsb=False):
    v = 0
    for bit in (bits[::-1] if lsb else bits):
        v = 2*v+bit
    return v


def edges(line, level):
    return [i for i in range(1,len(line)) if line[i]==level and line[i-1]!=level]


def changes(points):
    """A scheduled digital peer, with redundant level writes removed."""
    previous = 1
    data = []
    for t,v in points:
        if v != previous:
            data.append((t,v))
        previous = v
    return data


def flp():
    # OUT low asserts an external link-pulse driver for two 50 ns ticks.
    words = ['JMP start','octet:']
    for i in range(8):
        words += ['PIN OUT LOW 2','PIN OUT HIGH 1','DELAY 1243','X_PAYLOAD',
                  f'ANDI {1<<i}',f'JXZ gap{i}','DELAY 1','PIN OUT LOW 2',
                  'PIN OUT HIGH 1',f'JMP end{i}',f'gap{i}:','DELAY 5',
                  f'end{i}:',f'DELAY {1240 if i==7 else 1245}']
    return words+['RET','start:','CALL octet','NEXT','CALL octet','DELAY 3',
                  'PIN OUT LOW 2','PIN OUT HIGH 20']


def read_flp(out, clk, aux):
    pulses = edges(out,0)
    check(out.count(0)==2*len(pulses) and all(not out[p+1] for p in pulses), '100 ns pulse')
    offsets = [p-pulses[0] for p in pulses]
    check(offsets[-1]==40000 and all(t%1250==0 for t in offsets), 'pulse spacing')
    check(all(t in offsets for t in range(0,40001,2500)), '17 mandatory clock pulses')
    word = value([int(t in offsets) for t in range(1250,40000,2500)], True)
    check(word & 31 == 1 and word & 0x1e0 and word < 0x200, 'technology selector and ability')
    return word.to_bytes(2,'big')


add('Fast Link Pulse base page','Ethernet negotiation',20,
    'https://www.microchip.com/content/dam/mchp/documents/OTH/ApplicationNotes/ApplicationNotes/01120a.pdf#page=21',
    'One 2 ms ability advertisement at 20 MHz pulses active-low OUT for 100 ns per clock or mark, excluding the electrical driver and multi-burst negotiation.',
    flp(), read_flp, [job('6100','0061',40040,('out',1254)),job('e101','01e1',40040,('out',2505))])


def alert():
    # CLK high holds SCL low. OUT high releases SDA. Both need open-drain drivers.
    words = ['JMP begin','receive:','PIN OUT LOW 10']
    for _ in range(8):
        words += ['PIN CLK HIGH 3','SEND OUT MSB 7','PIN CLK LOW 10']
    words += ['PIN CLK HIGH 3','PIN OUT HIGH 7','PIN CLK LOW 6','TEST IN LOW 4']
    words += ['PIN CLK HIGH 10','PIN CLK LOW 6','TAKE IN MSB 4']*8
    # Master NACK, then STOP with at least one idle bit time.
    words += ['PIN CLK HIGH 10','PIN CLK LOW 10','PIN CLK HIGH 3','PIN OUT LOW 7',
              'PIN CLK LOW 10','PIN OUT HIGH 20','RET']
    # Follow the winning ARA address with Receive Byte at that actual target.
    return words+['begin:','BYTE 25','CALL receive','X_RX','ANDI 254','ADDI 1',
                  'TX_X','NEXT','CALL receive']


def alert_peer(answer, reading):
    points = []
    for start,b in [(5,answer),(424,reading)]:
        ack = start + 10 + 8*20
        points.append((ack+2,0))
        points.extend((ack+22+20*i,(b>>(7-i))&1) for i in range(8))
        points.append((ack+182,1))
    return job('0000',f'{answer|1:02x}',856,('out',start+24),rx=bytes([answer,reading]),
               input=changes(points))


def read_alert(out, clk, aux):
    starts = edges(clk,1)
    check(len(starts)==38 and clk.count(1)==380, 'SCL count')
    addresses = []
    for k in (0,19):
        pulses = starts[k:k+19]
        a = pulses[0]
        check(all(t-a==20*i and stable(clk,t,t+10) for i,t in enumerate(pulses)), 'SCL spacing')
        check(out[a-11] and not stable(out,a-10,a), 'START')
        bits = [stable(out,t+5,t+20) for t in pulses]
        check(all(bits[8:18]) and not bits[18] and out[a+380], 'release, NACK, STOP')
        addresses.append(value(bits[:8]))
    check(addresses[0]==0x19 and addresses[1]&1 and 16<=addresses[1]<240, 'ARA then read')
    return bytes(addresses[1:])


add('SMBus alert response and follow-up','Bus management',2,
    'https://smbus.org/specs/SMBus_3_3_1_20241020.pdf#page=74',
    'At 100 kHz Atlas reads a scripted alert winner on IN and addresses that device for a second byte on OUT with inverted CLK, testing both ACKs without PEC, clock stretching or competing targets.',
    alert(),read_alert,[alert_peer(0x58,0xb3),alert_peer(0x92,0x1d)],True)


def good_crc():
    """Prepend preamble and SOP. The host supplies 4b5b symbols and four EOP bits."""
    words = ['LDX 1','LINE_X','pre:']
    for i in [0,1]*2:
        words += ['NRZI 1','SEND OUT MSB 19',f'NRZI {i}','SEND OUT MSB 19']
    words[-1] = 'SEND OUT MSB 17'
    words += ['LOOP 16 pre','LDX 7','sync:']
    for _ in range(2):
        for i in range(5):
            words += ['NRZI 7','SEND OUT MSB 19',f'NRZI {i}','SEND OUT MSB 19']
        if _ == 0:
            words[-1] = 'SEND OUT MSB 17'
            words += ['LOOP 3 sync','LDX 14']
    # Toggle at every boundary. A one also toggles at the midpoint.
    words[-1] = 'SEND OUT MSB 18'
    words += ['LDX 0','byte:']
    for i in range(8):
        words += ['NRZI 0','SEND OUT MSB 17','X_PAYLOAD','XORI 255',f'NRZI {i}',
                  'SEND OUT MSB 14' if i==7 else 'SEND OUT MSB 18','LDX 0']
    words += ['JLAST end','NEXT','JMP byte','end:','DELAY 2','NRZI 0','SEND OUT MSB 40']
    return words


def read_pd(out, clk, aux):
    halves = field(out,3,20,298)
    check(not halves[0] and all(halves[i-1]!=halves[i] for i in range(2,298,2)), 'BMC boundary')
    bits = [a^b for a,b in zip(halves[::2],halves[1::2])]
    check(bits[:64]==[0,1]*32, 'preamble')
    code = [value(bits[i:i+5],True) for i in range(64,len(bits),5)]
    check(code[:4]==[24,24,24,17] and code[-1]==13,'SOP or EOP')
    table = [30,9,20,21,10,11,14,15,18,19,22,23,26,27,28,29]
    nibbles = [table.index(s) for s in code[4:-1]]
    packet = bytes(lo+16*hi for lo,hi in zip(nibbles[::2],nibbles[1::2]))
    check(int.from_bytes(packet[:2],'little') & 0xf1ff == 0x41, 'PD 2.0 sink GoodCRC header')
    check(crc32(packet[:2])==int.from_bytes(packet[2:],'little'), 'packet CRC')
    return packet[:2]


add('USB PD GoodCRC BMC packet','Configuration channel',12,
    'https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/138/USB_5F00_PD_5F00_R3_5F00_0-V2.0-20190829-_2B00_-ECNs-2020_2D00_02_2D00_07.pdf#page=73',
    'OUT serializes preamble through EOP at 300 kbit/s from a 12 MHz clock with host 4b5b header and CRC symbols, excluding CC voltages, line termination and power policy.',
    good_crc(),read_pd,[job('49797faf76f74adb','4100',5980,('out',51)),
                        job('4959bfec92dc49d5','410a',5980,('out',4999))])


def bell202():
    """Compile two message-type octets to continuous-phase zero-crossing tables."""
    words = ['X_PAYLOAD','ANDI 128','JXZ single','DELAY 1']
    for b in (0x80,0x04):
        if b==4:
            words += ['single:']
        phase = 0
        crossings = []
        for i,bit in enumerate([0]+[(b>>j)&1 for j in range(8)]+[1]):
            advance = 12 if bit else 22  # twelfths of a cycle per symbol
            for p in range(phase,phase+advance):
                if p%6==0:
                    crossings.append(i*5000+round(5000*(p-phase)/advance))
            phase += advance
        for i,(a,z) in enumerate(zip(crossings, crossings[1:]+[50000])):
            words += [f'PIN OUT {"HIGH" if i%2 else "LOW"} 1',f'DELAY {z-a-1}']
        if b==0x80:
            words += ['JMP finish']
    return words+['finish:','PIN OUT HIGH 2']


def read_bell(out, clk, aux):
    # Infer a bit from zero-crossing density, then check phase independently
    # by integrating the inferred frequency to each observed crossing.
    trans = sorted(edges(out,1)+edges(out,0))
    origin = trans[0]
    cycles = 0
    bits = []
    index = 0
    for i in range(10):
        a = origin+i*5000
        group = [t for t in trans if a<=t<a+5000]
        check(len(group) in (2,3,4), 'crossing count')
        bit = int(len(group)==2)
        freq = 1200 if bit else 2200
        for t in group:
            check(abs(cycles+(t-a)*freq/6000000-index/2) < 0.0002, 'phase discontinuity')
            index += 1
        cycles += freq/1200
        bits.append(bit)
    check(bits[0]==0 and bits[-1]==1 and value(bits[1:9],True) in (4,128), 'type or framing')
    return bytes([value(bits[1:9],True)])


add('Bell 202 caller ID type','Telephony',6,
    'https://www.nxp.com/docs/en/data-sheet/MC14LC5447.pdf#page=5',
    'TX bit 7 selects one 1200-baud SDMF or MDMF type byte on OUT with continuous 1200/2200 Hz phase at 6 MHz, omitting channel seizure, message content and analog filtering.',
    bell202(),read_bell,[job('04','04',50016,('out',19000)),job('80','80',50016,('out',22001))])


def serial_bits(x, parity=False):
    data = [(x>>k)&1 for k in range(8)]
    return [0]+data+([sum(data)%2] if parity else [])+[1]


def iolink():
    # Device role. Require a valid Direct Parameter 0x02 read (MC A2, CKT 00).
    words = ['WAIT IN LOW 8','DELAY 23']
    for b in serial_bits(0xa2,True)+serial_bits(0,True):
        words += [f'TEST IN {"HIGH" if b else "LOW"} 52']
    words[-1] = 'TEST IN HIGH 26'
    words += ['DELAY 104','PIN CLK HIGH 1']
    for i in range(2):
        if i:
            words += ['NEXT']
        words += ['RESET_CODEC','LDX 128','POLY_HI_X','X_PAYLOAD','PAYLOAD',
                  'PIN OUT LOW 51']
        for bit in range(8):
            words += [f'CRCP {bit}',f'SEND OUT LSB {50 if bit==7 else 51}']
        words += ['X_CRC_HI','TX_X','SEND OUT MSB 52','PIN OUT HIGH 52']
    return words+['PIN CLK LOW 4']


def io_trial(b, start):
    # Annex A.1 checksum compression from 8 to 6 bits, no device flags.
    r = b ^ 0x52
    cks = sum((bin(r&m).count('1')%2)<<n for n,m in enumerate((3,12,48,192,85,170)))
    pre = serial_bits(0xa2,True)+serial_bits(0,True)
    return job(f'{b:02x}{cks:02x}',f'{b:02x}',2800,('clk',1910),
               input=changes((start+52*i,v) for i,v in enumerate(pre)))


def read_io(out, clk, aux):
    begin = out.index(0)
    check(begin-1144-110 in (80,260), 'device response time')
    check(edges(clk,1)==[begin-6] and edges(clk,0)==[begin+1150], 'direction')
    data = []
    for start in (begin,begin+578):
        bits = field(out,start,52,11)
        check(bits[0]==0 and bits[-1]==1 and sum(bits[1:10])%2==0, '8E1')
        data.append(value(bits[1:9],True))
    b,c = data
    x = [(b^0x52)>>i & 1 for i in range(8)]
    expected = [x[0]^x[1],x[2]^x[3],x[4]^x[5],x[6]^x[7],
                x[0]^x[2]^x[4]^x[6],x[1]^x[3]^x[5]^x[7]]
    check(value(expected,True)==c and 4<=b<64,'short MinCycleTime or CKS')
    return bytes([b])


add('IO-Link COM2 device','Industrial response',2,
    'https://io-link.com/fileadmin/user_upload/Downloads/Package_2020/IOL-Interface-Spec_10002_V113_Jun19.pdf#page=220',
    'At 2 MHz ÷ 52 the device checks a TYPE_0 read on IN and drives a MinCycleTime reply on OUT with CLK direction, firmware parity and host checksum, excluding wake-up and the C/Q driver.',
    iolink(),read_io,[io_trial(20,80),io_trial(32,260)],True)


def lanc():
    # A camera supplies the start of each byte. Release during start and stop.
    words = []
    for i in range(2):
        if i:
            words += ['NEXT']
        words += ['WAIT IN LOW 16','DELAY 98','X_PAYLOAD','XORI 255','TX_X']
        words += ['SEND OUT LSB 104']*8 + ['PIN OUT HIGH 1']
    return words


def read_lanc(out, clk, aux):
    first = out.index(0)-3*104
    check(first>104 and all(out[:first]),'subcommand sync')
    pair = []
    for a in (first,first+1040):
        check(stable(out,a-104,a)==1 and stable(out,a+832,a+936)==1,'start and stop release')
        pair.append(255-value(field(out,a,104,8),True))
    check(pair[0]==40 and pair[1] in (53,55), 'zoom selection')
    return bytes(pair)


# Command table https://www.dreamvideo.it/download/lanc-protocol.pdf#page=2
def remote(data, t):
    return job(data,data,2400,('out',t+1311),
               input=[(t,0),(t+104,1),(t+1040,0),(t+1144,1)])


add('LANC field command','Camera control',1,
    'https://github.com/fred-dev/arduino_lanC/blob/master/LANC%20Documenation/sony_lanc.html',
    'At 1 MHz an external open-drain OUT buffer inserts two inverted zoom bytes at about 9600 baud after separate camera starts on IN, assuming field lock and omitting the remaining six slots.',
    lanc(),read_lanc,[remote('2835',60),remote('2837',208)])


def mstp():
    """Answer a specific Poll For Master. Require a valid input before enabling TX."""
    words = ['WAIT IN LOW 8','DELAY 23']
    for i,b in enumerate([85,255,1,None,None,0,0,None]):
        if b is not None:
            words += [f'TEST IN {"HIGH" if v else "LOW"} 52' for v in serial_bits(b)]
        else:
            words += ['TEST IN LOW 52']+['TAKE IN LSB 52']*8
            # Leave the driver disabled if a captured field differs from the profile.
            words += ['TEST IN HIGH 1','X_PAYLOAD','X_XOR_RX',f'JXZ match{i}',
                      'JMP discard',f'match{i}:','NEXT',f'DELAY {20 if i==7 else 46}']
    words += ['DELAY 2080','PIN CLK HIGH 1']
    for i,b in enumerate([85,255,2,None,None,0,0,None]):
        if b is None:
            if i!=3:
                words += ['NEXT']
            words += ['PAYLOAD']
        else:
            words += [f'BYTE {b}']
        words += ['PIN OUT LOW 52']+['SEND OUT LSB 52']*8+['PIN OUT HIGH 52']
    return words+['PIN CLK LOW 1','discard:','JLAST done','NEXT','JMP discard','done:']


def mstp_trial(encoded, at):
    # Header CRC values are provided with the two fixed station pairs.
    target,source,poll_crc,_,_,_ = bytes.fromhex(encoded)
    poll = bytes([85,255,1,target,source,0,0,poll_crc])
    bits = [bit for v in poll for bit in serial_bits(v)]
    return job(encoded,f'{target:02x}{source:02x}',10900,('clk',at+6300),
               input=changes((at+i*52,v) for i,v in enumerate(bits)),
               rx=bytes([target,source,poll_crc,0,0,0]))


def read_mstp(out, clk, aux):
    pos = out.index(0)
    check(pos-4160-2082 in (100,300) and edges(clk,1)==[pos-2], 'turnaround or enable')
    frame = bytearray()
    for _ in range(8):
        bits = field(out,pos,52,10)
        check(bits[0]==0 and bits[9]==1, 'MS/TP octet')
        frame.append(value(bits[1:9],True))
        pos += 520
        if len(frame)<8:
            a = out.index(0,pos)
            check(a-pos<=2,'inter-octet gap')
            pos = a
    check(edges(clk,0)==[pos] and frame[:3]==b'\x55\xff\x02' and frame[5:7]==b'\0\0',
          'reply type, size or driver release')
    r = 255
    for b in frame[2:]:
        r ^= b
        for _ in range(8):
            r = (r>>1) ^ (0x81 if r&1 else 0)
    check(r==0x55 and frame[3]!=frame[4] and max(frame[3:5])<128, 'CRC or station')
    return bytes([frame[4],frame[3]])


add('BACnet MS/TP poll reply','Building automation',2,
    'https://static.weg.net/medias/downloadcenter/hac/h27/WEG-CFW300-bacnet-user-manual-10006901889-en.pdf#page=9',
    'At 2 MHz ÷ 52 Atlas checks a specified poll on IN, waits 40 bit periods and enables a half-duplex reply on OUT with CLK direction and host CRCs, excluding token operation and the RS-485 driver.',
    mstp(),read_mstp,[mstp_trial('07015e0107b1',100),mstp_trial('260d6e0d267a',300)],True)


def token():
    # NRZI changes at the boundary for zero and holds for one. Choose
    # the midpoint separately so J and K have no midpoint transition.
    words = ['LDX 1','LINE_X']
    for i,s in enumerate('JK0JK000'+'76543210'+'JK1JK100'):
        if s.isdigit() and 8<=i<16:
            x,b = 'X_PAYLOAD',int(s)
        else:
            x,b = 'LDX 1',int(s in 'K0')
        words += [x,f'NRZI {b}','SEND OUT MSB 4','LDX 1',
                  f'NRZI {0 if s in "JK" else 1}','SEND OUT MSB 4']
    return words+['DELAY 2']


def read_token(out, clk, aux):
    halves = field(out,4,6,48)
    previous = 1
    code = []
    for a,b in zip(halves[::2],halves[1::2]):
        code.append(('J' if a==previous else 'K') if a==b else ('1' if a==previous else '0'))
        previous = b
    symbols = ''.join(code)
    check(symbols[:8]=='JK0JK000' and symbols[16:]=='JK1JK100', 'ring delimiters')
    ac = int(symbols[8:16],2)
    check(ac&31==0,'fresh token, zero monitor and reservations')
    return bytes([ac>>5])


add('IEEE 802.5 priority token','Token passing',48,
    'https://hallaweb.jlab.org/tech/Detectors/public_html/manuals/data_sheets-manuals/G-I/I/ieee/802/802-5/802.5-1998.pdf#page=125',
    'OUT emits a 4 Mbit/s free token at 48 MHz including differential Manchester J and K violations and a host priority, excluding station insertion, repetition and ring management.',
    token(),read_token,[job('00','00',304,('out',19)),job('a0','05',304,('out',255))])


def dynamic_address():
    # Begin during the released-high interval preceding the repeated START.
    # The ninth clock after assigning the address samples the target ACK.
    words = ['BYTE 253','PIN OUT LOW 8']
    for _ in range(8):
        words += ['PIN CLK HIGH 2','SEND OUT MSB 6','PIN CLK LOW 8']
    ack = ['PIN CLK HIGH 2','PIN OUT HIGH 6','PIN CLK LOW 4','TEST IN LOW 4']
    words += ack
    for i in range(8):
        words += [f'recv{i}:','PIN CLK HIGH 8','PIN CLK LOW 3','TAKE IN MSB 3',f'LOOP 8 recv{i}']
        words += ['NEXT' if i<7 else 'PAYLOAD']
    for _ in range(8):
        words += ['PIN CLK HIGH 2','SEND OUT MSB 6','PIN CLK LOW 8']
    return words + ack + ['PIN CLK HIGH 2','PIN OUT LOW 6','PIN CLK LOW 8','PIN OUT HIGH 8']


def daa_trial(identity, assignment):
    identity = bytes.fromhex(identity)
    wire = [(139,0)]
    for i in range(64):
        wire += [(155+16*i, identity[i//8]>>(7-i%8)&1)]
    wire += [(1179,1),(1307,0),(1323,1)]
    return job('00'*7+assignment,f'{int(assignment,16)>>1:02x}',1360,('clk',1010),
               rx=identity,input=changes(wire))


def read_assignment(out, clk, aux):
    lows = edges(clk,1)
    check(len(lows)==83 and clk.count(1)==83*8 and all(t-lows[0]==16*i and stable(clk,t,t+8)
          for i,t in enumerate(lows)), 'DAA clock train')
    check(lows[0]>=8 and not stable(out,lows[0]-8,lows[0]),'repeated start')
    bits = [stable(out,t+3,t+16) for t in lows]
    check(value(bits[:8])==0xfd and all(bits[8:73]),'broadcast read then PID, BCR, DCR release')
    address = bits[73:81]
    check(sum(address)%2==1 and bits[81:]==[1,0] and out[lows[-1]+16],'parity, ACK release or stop')
    v = value(address[:7])
    check(8<=v<120 and bin(v^126).count('1')>1,'unicast address')
    return bytes([v])


add('I3C ENTDAA address slot','Bus arbitration',16,
    'https://ww1.microchip.com/downloads/aemDocuments/documents/MCU08/ApplicationNotes/ApplicationNotes/TB3340-Using-I3C_TargetModule-8-bit-PIC-MCU-DS90003340.pdf#page=7',
    'One 1 MHz dynamic-address slot uses OUT and inverted CLK with external open-drain drivers, captures a scripted 64-bit winner on IN and checks both ACKs, assuming a prior ENTDAA command without modeling competing targets.',
    dynamic_address(),read_assignment,
    [daa_trial('02460208117a0000','4a'),daa_trial('0410240855330000','62')],True)


def rffe():
    """Use one active-high AUX output enable from SSC to bus park."""
    words = ['DELAY 8','PIN AUX HIGH 8','PIN OUT LOW 7','PAYLOAD']
    for bit in range(22):
        if bit and bit%8==0:
            words += ['NEXT','PAYLOAD']
        words += ['PIN CLK HIGH 1','SEND OUT MSB 7',f'PIN CLK LOW {6 if bit in (7,15) else 8}']
    return words+['PIN CLK HIGH 1','PIN OUT LOW 7','MASK UO 6 0 8']


def read_rffe(out, clk, aux):
    starts = edges(clk,1)
    check(len(starts)==23 and all(t-starts[0]==16*i and stable(clk,t,t+8)
          for i,t in enumerate(starts)) and clk.count(1)==184, 'SCLK')
    a,z = starts[0],starts[-1]
    check(edges(aux,1)==[a-16] and edges(aux,0)==[z+8], 'bus ownership')
    check(field(out,a-16,8,2)==[1,0] and not stable(out,z+1,z+8), 'SSC or park')
    bits = [stable(out,t+3,t+15) for t in starts[:-1]]
    check(sum(bits[:13])%2 and sum(bits[13:])%2,'odd parity')
    check(bits[4:7]==[0,1,0] and any(bits[:4]), 'individual write')
    return bytes([value(bits[:4]),value(bits[7:12]),value(bits[13:21])])


add('MIPI RFFE register write','Device interface',16,
    'https://www.skyworksinc.com/-/media/55EB22EB679B42B99ECA74D77F396BA7.pdf#page=14',
    'For a fictional peripheral at 1 MHz CLK, AUX gates OUT through start, two host-packed odd-parity fields and a half-clock bus park, excluding peripheral behavior and electrical timing.',
    rffe(),read_rffe,[job('34534c','030569',420,('aux',383)),
                      job('64be54','060bca',420,('clk',251))],True)
