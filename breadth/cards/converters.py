"""Converter fixtures. All voltages and analog stages are outside the model.

One ideal tick is 1/clock microseconds. Tests operate only at the digital
boundary. Every reader works from pin samples, independently of the program.
"""
CASES = []


def case(name, clock, url, scope, instructions, read, *tests, wide=True):
    CASES.append(dict(name=name, family='Converter interfaces', clock=clock, url=url,
                      scope=scope, asm='\n'.join(instructions+['HALT']), decode=read,
                      trials=list(tests), wide=wide))


def trial(tx, ticks, damage, result=None, **more):
    return dict(tx=bytes.fromhex(tx), ticks=ticks, damage=damage,
                expected=bytes.fromhex(result or tx), **more)


def check(good, why):
    if not good:
        raise ValueError(why)


def edges(pin):
    return [i for i in range(1,len(pin)) if pin[i]!=pin[i-1]]


def steady(pin, a, b):
    check(0<=a<b<=len(pin) and pin.count(pin[a],a,b)==b-a, 'bad level duration')
    return pin[a]


def number(bits):
    n = 0
    for bit in bits:
        n = 2*n+bit
    return n


def octets(bits, lsb=False):
    check(len(bits)%8==0, 'byte alignment')
    return bytes(number(bits[i:i+8][::-1] if lsb else bits[i:i+8]) for i in range(0,len(bits),8))


def read_x9c(out, clk, aux):
    # CS high with INC low keeps the change volatile.
    enables,inc = edges(out),edges(clk)
    check(out[0] and len(enables)==2 and inc and len(inc)%2==0, 'select or step count')
    a,b = enables
    check(inc[0]<a<inc[1] and inc[-1]+4<=b and not clk[b], 'store or deselect')
    check(all(y-x>=4 for x,y in zip(inc,inc[1:])), 'INC high or low time')
    up = steady(aux,a-2,b)
    n = len(inc)//2
    check(1<=n<=49, 'move from tap 50')
    return bytes([up*128+n])


case('X9C103 volatile wiper', 1,
     'https://www.renesas.com/en/document/dst/x9c102-x9c103-x9c104-x9c503-datasheet#page=7',
     'OUT selects a simulated tap-50 device, CLK counts falling INC edges with AUX direction and deselection holds INC low to avoid a store, excluding resistance and settling.',
     ['DELAY 8','X_PAYLOAD','ANDI 128','JXZ down','PIN AUX HIGH 4','down:',
      'PIN CLK HIGH 6','PIN OUT LOW 6','X_PAYLOAD','ANDI 127','step:',
      'PIN CLK LOW 6','ADDI 255','JXZ stop','PIN CLK HIGH 6','JMP step',
      'stop:','PIN OUT HIGH 12'],
     read_x9c, trial('85',180,('clk',31)), trial('09',220,('out',55)))


def brightness():
    # Each change starts with a falling edge. Decode the next choice during high.
    lines = ['DELAY 8','PIN OUT LOW 256','DELAY 344','PIN OUT HIGH 116']
    for i in range(8):
        lines += ['X_PAYLOAD',f'ANDI {128 >> i}',f'JXZ down{i}','DELAY 1',
                  'PIN OUT LOW 32',f'JMP up{i}',f'down{i}:','PIN OUT LOW 242',
                  f'up{i}:','PIN OUT HIGH 8']
    return lines


def read_brightness(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    e = edges(out)
    check(len(e)==18 and e[1]-e[0]>=550 and 100<=e[2]-e[1]<=150, 'ILED off or start')
    bits = []
    for a,b in zip(e[2::2],e[3::2]):
        check(b-a in (34,242), 'direction pulse')
        bits.append(int(b-a<75))
    check(all(b-a>=2 for a,b in zip(e[3::2],e[4::2])), 'step spacing')
    return octets(bits)


case('TPS61060 single-wire dimming', 1,
     'https://www.ti.com/lit/an/slva226/slva226.pdf#page=3',
     'OUT disables brightness control for 600 µs and sends a 120 µs start followed by eight independent up or down steps, excluding boost operation and light output.',
     brightness(), read_brightness, trial('b4',2900,('out',628)),
     trial('31',2900,('out',744)), wide=False)


def clock_byte(data='OUT', order='MSB'):
    return ['byte:',f'SEND {data} {order} 8','PIN CLK HIGH 8','PIN CLK LOW 6','LOOP 8 byte','RET']


def burst(data,clk,count):
    e = edges(clk)
    check(not clk[0] and len(e)==2*count, 'wrong clock count')
    bits = []
    for j,(a,b) in enumerate(zip(e[::2],e[1::2])):
        check(b-a==8 and (not j or e[2*j-1]+8<=a), 'clock width')
        bits.append(steady(data,a-8,b+4))
    return bits,e[0],e[-1]


def read_dds(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    bits,start,end = burst(out,clk,40)
    u = edges(aux)
    check(len(u)==2 and u[0]>=end+8 and u[1]-u[0]==16, 'update edge')
    word = octets(bits,True)
    check(not word[-1]&7, 'reserved or power-down bit')
    return word


case('AD9850 DDS update', 16,
     'https://www.analog.com/media/en/technical-documentation/data-sheets/ad9850.pdf#page=12',
     'In established serial mode CLK loads a 32-bit frequency word and five-bit phase from OUT LSB first before AUX latches the update, omitting startup and waveform synthesis.',
     ['JMP load']+clock_byte(order='LSB')+['load:','PAYLOAD','CALL byte','JLAST latch',
      'NEXT','JMP load','latch:','PIN AUX HIGH 16','PIN AUX LOW 16'],
     read_dds, trial('33 33 33 33 00',1080,('aux',1000)),
     trial('d7 a3 70 0a 68',1080,('clk',121)))


def read_stack(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    bits,start,end = burst(out,clk,17)
    enable = edges(aux)
    check(len(enable)==2 and enable[0]+8<=start and enable[1]>=end+8, 'RST frame')
    return bytes([bits[0]]) + octets(bits[1:])


case('DS1267 stacked wipers', 8,
     'https://www.analog.com/media/en/technical-documentation/data-sheets/DS1267.pdf#page=3',
     'One active-high AUX window accepts a stack selector on OUT then wiper 1 and wiper 0 MSB first on CLK, ending with the falling latch edge and omitting cascade readback.',
     ['JMP begin']+clock_byte()+['begin:','PIN AUX HIGH 8','PAYLOAD','SEND OUT LSB 8',
      'PIN CLK HIGH 8','PIN CLK LOW 8','NEXT','PAYLOAD','CALL byte','NEXT','PAYLOAD',
      'CALL byte','PIN AUX LOW 16'],
     read_stack,trial('00 30 c1',480,('aux',73)),trial('01 fe 04',480,('clk',160)))


def read_dac(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    enable,e = edges(out),edges(clk)
    check(len(enable)==2 and len(e)==54 and enable[0]<e[0] and enable[1]>e[-1], 'CS frame')
    widths = [b-a for a,b in zip(e,e[1:])]
    check(widths[:5]==[640,32,1280,32,2200] and widths[5]>=256, 'clock reset signature')
    bits = []
    for i,(a,b) in enumerate(zip(e[6::2],e[7::2])):
        check(b-a==8 and a-e[5+2*i]>=8, 'write clock')
        bits.append(steady(aux,a-6,b+4))
    check(number(bits[:8])==0x20, 'two-byte DIR command')
    return octets(bits[8:])


case('DAC1220 clock reset and register write', 2,
     'https://www.ti.com/lit/ds/symlink/dac1220.pdf#page=11',
     'With an assumed stable 2 MHz XIN, OUT selects the converter while CLK issues its unequal reset pulses then clocks two DIR bytes from AUX, excluding calibration and output response.',
     ['JMP begin']+clock_byte('AUX')+
     ['begin:','PIN OUT LOW 16','PIN CLK HIGH 256','DELAY 384','PIN CLK LOW 32',
      'PIN CLK HIGH 256','DELAY 1024','PIN CLK LOW 32','PIN CLK HIGH 256','DELAY 1944',
      'PIN CLK LOW 256','BYTE 32','CALL byte','PAYLOAD','CALL byte','NEXT','PAYLOAD',
      'CALL byte','DELAY 32','PIN OUT HIGH 16'],
     read_dac, trial('18 de',5200,('clk',117)),trial('a3 1e',5200,('clk',2432)))


def external_clock(first, count, period):
    # Inverted SCLK on IN. Logical falling edge is the second change.
    half = period//2
    return [(first+i*half,i%2) for i in range(count*2)]


def reply(label, n, order='MSB'):
    return [label+':','WAIT IN LOW 8','WAIT IN HIGH 4',f'SEND OUT {order} 1',f'LOOP {n} {label}']


def read_max(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    e = edges(out)
    check(len(e)>=2 and e[0]==12 and e[1]-e[0]==480, 'busy time')
    # First positive clock samples end-of-conversion. Data changes 37.5 ns
    # after each falling edge of the 1 MHz stimulus.
    check(steady(out,e[1],683), 'end of conversion')
    bits = [steady(out,k,k+80) for k in range(683,1643,80)]
    check(all(out[1643:]), 'end of reply')
    return number(bits).to_bytes(2,'big')


case('MAX1241 conversion responder', 80,
     'https://www.analog.com/media/en/technical-documentation/data-sheets/max1240-max1241.pdf#page=12',
     'With selection assumed, OUT holds busy for 6 µs then returns a right-aligned 12-bit conversion to inverted 1 MHz SCLK on IN, modeling release as high and omitting acquisition.',
     ['DELAY 12','PIN OUT LOW 240','DELAY 240','PIN OUT HIGH 20','PAYLOAD']+
     reply('top',8)+['NEXT','PAYLOAD']+reply('bottom',4)+['WAIT IN LOW 4','WAIT IN HIGH 4'],
     read_max, trial('5b 90',1680,('out',137),'05 b9',input=external_clock(640,13,80)),
     trial('c8 60',1680,('out',1232),'0c 86',input=external_clock(640,13,80)), wide=False)


def read_mcp(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    # The second falling edge produces NULL. After D0 the mirror starts at D1.
    check(all(out[:143]) and not steady(out,143,183), 'null or sample interval')
    bits = [steady(out,k,k+40) for k in range(183,1103,40)]
    check(bits[12:]==bits[10::-1] and all(out[1103:]), 'reverse read or release')
    return number(bits[:12]).to_bytes(2,'big')


case('MCP3201 reflected read', 40,
     'https://pdf.direnc.net/upload/mcp3201-cisn-datasheet.pdf#page=14',
     'OUT returns NULL, D11 through D0 and D1 through D11 on inverted SCLK events at IN, retaining the high byte locally with three reflected bits host-packed and CS assumed.',
     ['X_PAYLOAD','TX_X','WAIT IN LOW 2','WAIT IN HIGH 2','WAIT IN LOW 2','WAIT IN HIGH 2',
      'PIN OUT LOW 1'] + reply('byte',8) + ['NEXT','PAYLOAD'] + reply('turn',7) +
     ['TX_X'] + reply('reverse',8,'LSB') + ['WAIT IN LOW 2','WAIT IN HIGH 2'],
     read_mcp, trial('b8 92',1160,('out',160),'0b 89',input=external_clock(80,26,40)),
     trial('37 6c',1160,('out',877),'03 76',input=external_clock(80,26,40)), wide=False)


def ltc_clock():
    # 12 MHz / 625 = 19.2 kHz. Read 7 bits after EOC, then 3 full bytes.
    lines = ['PAYLOAD','WAIT IN LOW 4','PIN OUT LOW 1','SEND CLK MSB 256',
             'DELAY 19','PIN OUT HIGH 256','DELAY 56']
    for j,n in enumerate((7,8,8,8)):
        for i in range(n):
            gap = 54 if i==n-1 and j<3 else 56
            lines += ['PIN OUT LOW 1','SEND CLK MSB 256','DELAY 56',
                      'PIN OUT HIGH 256',f'DELAY {gap}']
        if j<3:
            lines += ['NEXT','PAYLOAD']
    return lines + ['PIN CLK HIGH 160','TEST IN HIGH 4']


def read_ltc(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    pulses = edges(out)
    check(len(pulses)==64 and pulses[1]-pulses[0]==276, 'EOC test delay')
    bits = []
    for i,(a,b) in enumerate(zip(pulses[::2],pulses[1::2])):
        check(b==pulses[1]+625*i and (not i or b-a==313), 'internal SCK')
        bits.append(steady(clk,a+1,b+312))
    check(bits[:2]==[0,0] and bits[2]!=bits[3], 'EOC, dummy or range')
    check(steady(clk,pulses[-1]+312,pulses[-1]+472), 'new EOC')
    return octets(bits)


case('LTC2400 internal clock', 12,
     'https://www.analog.com/media/en/technical-documentation/data-sheets/2400fa.pdf#page=20',
     'A low CS on IN fetches a completed sample with 23 µs EOC test then 32 internal 19.2 kHz SCK edges on OUT and status, code and sub-LSBs on CLK, excluding conversion time and high impedance.',
     ltc_clock(),read_ltc, trial('23 0d f7 04',20600,('out',267),input=[(52,0),(20060,1)]),
     trial('1f 35 29 ac',20600,('clk',12473),input=[(127,0),(20150,1)]))


def read_ddc(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    request = edges(out)
    bits,start,end = burst(aux,clk,40)
    check(len(request)==2 and request[0]==24 and request[1]+8<=start, 'valid or request')
    check(end+8<len(out), 'truncated retrieval')
    # The first field is input 2. Split at a nibble, independently of TX bytes.
    return number(bits[:20]).to_bytes(3,'big') + number(bits[20:]).to_bytes(3,'big')


case('DDC112 dual integrator retrieval', 16,
     'https://www.ti.com/lit/an/sbaa026/sbaa026.pdf#page=2',
     'OUT asserts DVALID and releases it on DXMIT at IN before a local test clock CLK reads two packed 20-bit results on AUX in input 2 then input 1 order, excluding switching and integration.',
     ['JMP start'] + clock_byte('AUX') +
     ['start:','DELAY 22','PIN OUT LOW 1','WAIT IN LOW 4','PIN OUT HIGH 8',
      'more:','PAYLOAD','CALL byte','JLAST done','NEXT','JMP more','done:','WAIT IN HIGH 8'],
     read_ddc,trial('12 34 5a bc de',1400,('out',35),'01 23 45 0a bc de',input=[(60,0),(1190,1)]),
     trial('cb a9 8f 0e d1',1400,('clk',343),'0c ba 98 0f 0e d1',input=[(190,0),(1310,1)]))


def read_color(out,clk,aux):
    if not out[0] or (clk and clk[0]) or (aux and aux[0]):raise ValueError('wrong initial polarity')
    e = edges(out)
    check(len(e)==2 and e[0]==40, 'enable window')
    a,b = e
    code = 2*steady(clk,a-12,b)+steady(aux,a-12,b)
    # First input fall at tick 80, then four full periods, two synchronizer
    # clocks and the one issue clock after the fifth falling edge.
    period,extra = divmod(b-83,4)
    check(not extra and 16<=period<=250, 'period from enable window')
    return bytes([code,period])


def color_trial(channel,period,damage):
    signal = [(80+i*(period//2),i%2) for i in range(10)]
    return trial(channel,1200,damage,channel+f'{period:02x}',input=signal)


case('TCS3200 photodiode selection', 4,
     'https://www.laskakit.cz/user/related_files/taos-tcs3200-datasheet.pdf#page=2',
     'CLK and AUX select blue or green before OUT enables a settled synthetic square wave on IN, then four periods after the first falling edge set the gate length without modeling optical response.',
     ['X_PAYLOAD','ANDI 2','JXZ blue','PIN CLK HIGH 1','blue:','PIN AUX HIGH 36',
      'PIN OUT LOW 1','WAIT IN LOW 4']+['WAIT IN HIGH 4','WAIT IN LOW 4']*4+[
      'PIN OUT HIGH 32'],
     read_color,color_trial('01',64,('aux',70)),color_trial('03',180,('out',654)))
