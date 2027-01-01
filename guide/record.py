"""Regenerate the interactive selections directly from the published pin records."""
from bisect import bisect_right
from pathlib import Path
import itertools
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wave as pins


def segments():
    mixed = ['UO1 SPI', 'PAD4 UART', 'PAD6 SCL', 'UO7 direction', 'UO5 Manchester', 'PAD3 MDC']
    serial = ['EXT0 peer', 'OE0 Atlas', 'PAD0 wire', 'UO4 UART']
    usb = ['UI3 D−', 'UI4 D+', 'UO3 enable', 'UO1 D−', 'UO2 D+']
    eth = ['PAD4 RX_DV', 'UI5 RXD', 'UO3 TX_EN', 'UO2 TXD']
    for center, title, detail in [
        (214342, 'Six edges', 'The peers start at different times. All six lanes change a pin on the marked clock.'),
        (237686, 'A bad stop bit', 'B detected a bad stop bit earlier. The expected UART reply is absent here. Five other transitions still land on the reference clock.'),
        (261606, 'Change one bit', 'The SPI command changes from 76 to 56 hex. The reply now starts with a one. The other five pins still change at the marker.'),
        (319414, 'Replace B', 'The five active lanes change pins on the same tick as bit 24 of the memory echo. B stays paused.'),
    ]:
        yield 'mixed', title, detail, center - 360, center + 361, center, mixed
    sensor = ROOT / 'examples/extensions/ibus/observer.json'
    for row in json.loads(sensor.read_bytes())['trials']:
        if row['id'] not in ('sample','next','bad-sum-low','stop-final'):
            continue
        start = row['concurrent_start']
        edges = row['tx_low_or_release']
        place = edges[0] if edges else row['rx_window'][-1]
        message = 'Request ' + row['request'] + ' hex. '
        if edges:
            message += 'The sensor begins its reply after '+str(row['turnaround'])+' clocks and sends '+row['reply']+' hex. B keeps sending on UO4.'
        else:
            message += 'The sensor rejects the packet. OE0 stays low. Check the external waveform and the framing separately.'
        name = {'sample':'Temperature sample','next':'Checksum carry','bad-sum-low':'Bad checksum','stop-final':'Broken stop bit'}[row['id']]
        yield 'ibus', name, message, start, start + 61600, start + place, serial
    yield 'usb_ls','USB OUT','The token and data pass. UO3 enables the ACK three bit times after the end of the data packet.',197300,203640,202280,usb
    yield 'usb_ls','Flipped USB bit','A changed data bit fails CRC16. UO3 stays low during the reply slot.',266390,272780,271496,usb
    yield 'ethernet10','ARP reply','A valid broadcast asks for 192.0.2.1. At the TX_EN rise the unicast reply begins. One bit occupies nine clocks.',198120,209600,204292,eth
    yield 'ethernet10','Corrupt check sequence','Only the first check bit changes. No transmit enable follows this request.',211300,222780,217475,eth
    yield 'spi_target','SPI register','A mode-0 controller writes 96 hex. Clock the register back in the next selection.',197810,199160,198504,['UI3 select','UI4 clock','PAD0 MOSI','UO1 MISO']

    can = ['EXT0 peer', 'OE0 Atlas', 'PAD0 bus']
    yield 'arbitration', 'Lost at ID0', 'Atlas sends 403 hex. The peer wins with 402. Atlas releases the wire and takes it back only for ACK, 120 clocks starting at the marker.', 218888, 226000, 224548, can
    yield 'arbitration', 'Damaged winner', 'The same sender wins but the CRC fails. Atlas stays off the bus through the expected ACK time.', 226110, 233222, 231770, can
    yield 'usb_control', 'Descriptor', 'First eight bytes of the device descriptor. The three drive intervals are the setup ACK, the data packet and the final ACK. The marker starts the data packet.', 197200, 222330, 209076, usb
    yield 'i2c_target', 'First read', 'Atlas acknowledges address 52 hex and returns zero on the next eight clocks. It keeps SDA low across the boundary. A six-clock release here exposed a bug in the first program.', 197360, 209190, 202788, ['PAD3 SCL', 'EXT5 peer', 'OE5 Atlas', 'PAD5 SDA']
    yield 'ps2_host', 'Identify', 'F holds the clock low before sending F2 hex. The keyboard supplies the clock pulses and a physical ACK. Its following FA byte is a separate reply.', 255000, 359100, 267052, ['OE3 inhibit', 'PAD3 clock', 'OE5 Atlas', 'EXT5 peer', 'PAD5 data']
    tape = ['UI3 sliced', 'UO3 valid', 'UO1 clock', 'UO2 data']
    yield 'fsk_rx', 'Good block', 'The simulated cassette runs at compressed timing. The file passes both checksums. Read 96 hex on eight rising clocks while valid is high. The return to idle is outside the byte. Zoom in to see individual data bits.', 230715, 231794, 231582, tape
    yield 'fsk_rx', 'Damaged byte', 'Changing a file byte without updating its CRC gives status 3. The qualification line stays low and no output byte appears.', 369915, 370994, 370782, tape

    i2c = ['PAD3 SCL', 'EXT5 peer', 'OE5 Atlas', 'PAD5 SDA']
    yield 'eeprom', 'Five ACKs, late STOP', (
        'Each OE5 pulse acknowledges a byte. At tick 266,625 SCL rises. The controller holds SDA low for 1,500 more clocks. F times out before STOP and leaves the old page visible.'
    ), 259560, 268315, 266625, i2c
    yield 'eeprom', 'Read after timeout', (
        'After the repeated START and A5 address, sample SDA on SCL rises from tick 287,976. The old two-byte page returns AD 36 AD in hex. The pointer wraps and the controller NACKs the third byte. Reset erases this page.'
    ), 281800, 304700, 287976, i2c

    for focus, title, detail in [
        (202280, 'First delivery', 'Lane A accepts DATA0 carrying 5A hex. At the marker A starts an ACK lasting 19 bit times. At the right edge the host reads two bytes on UO0. Together they form one record, 5A 01 hex.'),
        (209203, 'Retry after lost ACK', 'The peer repeats DATA0 as if it missed the first ACK. A sends the same ACK again. This time the host reads 00 81 hex. Bit 7 flags a retry by PID, so there is no second delivery.'),
        (216089, 'Damaged retry', 'One payload bit changes without a CRC update. At the expected ACK tick UO3 stays low through the entire reply slot. The first UO0 reply reports fault 4.'),
    ]:
        yield 'usb_retry', title, detail, focus - 2820, focus + 1572, focus, usb + ['UO0 host']

    cue = ['UI3 select', 'UI4 clock', 'UO1 reply', 'UI5 grant', 'OE4 busy', 'UO4 UART']
    yield 'curtain', 'Withdraw permission', (
        'B starts 92 hex ten clocks after grant. Dropping permission 300 clocks into the byte does not interrupt it or its inverse.'
    ), 201100, 206130, 201530, cue
    yield 'curtain', 'Cut the reply', (
        'Bit 18 is low. The console deselects after bit 20. The incomplete acceptance never reaches the sign.'
    ), 202120, 202510, 202315, cue
    for t, title, desc in [
        (584052, 'Already configured', 'The status ACK never reached the device. Endpoint 1 starts sending DATA0 with byte 2A. The host acknowledges it later.'),
        (629332, 'Lost report ACK', 'Replaying control status did not reset the interrupt toggle. DATA1 carries byte 35. The ACK goes missing.'),
        (651972, 'Same report again', 'After missing and damaged acknowledgments the same DATA1 returns. This time the host sends ACK.'),
        (742532, 'One address bit', 'A valid CRC does not help the wrong address. Bit 6 changed. UO6 stays high at the expected reply time.'),
        (753852, 'Retry DATA0', 'After a short handshake ending and seven wrong addresses, retry byte 2A. UO6 enables low. OE5 sinks D− and OE7 requests SE0.'),
    ]:
        yield 'usb_enum', title, desc, t-1600, t+2760, t, [
            'UI3 RX D−', 'UI4 RX D+', 'UO4 grant', 'UO6 enable', 'OE5 sink', 'OE7 SE0']
    ledger = ['UI3 trigger', 'UI4 request', 'OE0 A reply', 'PAD0 return', 'OE4 B byte', 'OE2 D pulse']
    for focus, title, detail in [
        (480346, 'Discarded reply', 'The requester ignores DC 1A. At the marker A begins its reply with a low start bit. B and D are already driving their own pads.'),
        (485026, 'Slower retry', 'The request now takes 33 clocks per bit instead of 31. A repeats DC 1A at 32 clocks per bit. B changes its byte from 36 to C9.'),
        (489598, 'Damaged checksum', 'The check byte changes from 5C to DC. At the expected start A stays silent. B and D still drive. D now holds its line low for 160 clocks.'),
    ]:
        yield 'ledger', title, detail, focus - 1664, focus + 752, focus, ledger

    events = ['UI3 A input', 'UO1 A pulse', 'UI5 B input', 'UO4 B pulse', 'UI2 host CS']
    yield 'recovery', 'Ninth event', (
        'Both lanes pulse on event eight. Six clocks after the ninth falling edge, only B pulses. B discards results locally. A has eight results waiting while the host replaces F.'
    ), 413200, 415030, 414914, events
    yield 'recovery', 'Drain the backlog', (
        'The host resumes reading. A emits nine delayed pulses with no new falling edges. Of 20 scheduled events, A retained 17 and lost three at this spacing. B has already finished.'
    ), 436060, 437034, 436160, events

    for base, title, detail in [
        (216191, 'Quiet read', 'B is paused. UO0 stays high. At tick 233,506 F pulls SDA low to acknowledge the read address. Compare the same edge during the update.'),
        (250847, 'Read during update', 'The host sees the first bit of B’s echo at 267,313. F still acknowledges at exactly the same offset, 17,315 clocks into the trial. The read returns AD 36 hex in both trials.'),
    ]:
        yield 'live_memory', title, detail, base + 16279, base + 29500, base + 17315, i2c + ['UO0 host', 'PAD0 A pulse']


    # Center each view on a decoded event in the saved wire capture.
    results = json.loads((ROOT / 'examples/extensions/switch/capture/decision.txt').read_bytes())
    pin = ['UI5 UART RX','EXT4 console','OE4 B drive','PAD4 wire']
    for key,title,hint in [
        ('retained','After a bad tag','B still returns 96 hex to UART request 69. UIO4 sinks the start bit.'),
        ('unknown','An unsupported command','The console sends 01 on UIO4. The line releases after stop. B never takes ownership.'),
        ('status_23','One wire, two owners','The console sends 00 and releases UIO4. B now sinks the first bit of the ID reply 09 00 23.'),
        ('restored','Back to UART','After rollback the same 69 on UI5 gets 96 again on UIO4. The console remains silent.')
    ]:
        item = results['pins']['endpoint'][key]
        request = item['request']
        reply = item['response']
        edge = reply['start'] if reply else request['end']
        end = reply['end'] if reply else edge+1300
        yield 'switch',title,hint,item['start']+request['start']-240,item['start']+end+240,item['start']+edge,pin
    center = results['host']['rollback'][0]
    yield 'switch','Rollback on five edges',(
        'UO0 acknowledges the rollback of B. Five other wires change on the same clock.'
    ),center-360,center+361,center,['UO0 receipt',mixed[0],*mixed[2:]]


def sample(line, tick):
    """Initial level followed by transition offsets, including the marked tick."""
    return line[0] ^ ((bisect_right(line, tick, lo=1) - 1) % 2)


def i2c_cells(observed, count):
    """Last data cells on SCL rises, excluding the rise for STOP."""
    scl = observed['PAD3']
    rises = scl[1+scl[0]::2][-(9*count+1):-1]
    assert len(rises) == 9*count
    bits = [sample(observed['PAD5'], t) for t in rises]
    return rises[0], [(sum(bits[i+j] << (7-j) for j in range(8)), bits[i+8])
                      for i in range(0, len(bits), 9)]


def capture():
    cases = []
    for name, group in itertools.groupby(segments(), lambda item: item[0]):
        stim, values = pins.load(name)
        intervals = []
        quiet = None
        pos = 0
        for pair in stim.splitlines():
            n, bits = pair.split()
            intervals.append((pos, pos + int(n), int(bits, 16)))
            pos += int(n)
        for _, title, desc, start, stop, focus, names in group:
            assert 0 <= start <= focus < stop <= pos
            data = {k: [] for k in names}
            previous = {}
            speeds = set()
            count = 0
            for lo, hi, inputs in intervals:
                if lo >= stop:
                    break
                if hi <= start:
                    continue
                speeds.add(90 if inputs & 0x40000 else 60)
                for t in range(max(start, lo), min(stop, hi)):
                    count += 1
                    word = int(values[t*7:t*7+6], 16)
                    enables = word >> 8
                    ports = dict(UI=inputs>>8, EXT=inputs, UO=word>>16, OE=enables, PAD=inputs & (~enables | word))
                    for label in names:
                        p = label.split()[0]
                        level = (ports[p[:-1]] >> int(p[-1])) & 1
                        if level != previous.get(label):
                            data[label].append(level if t == start else t-start)
                            previous[label] = level
            assert len(speeds)==1 and count==stop-start
            if name == 'mixed':
                targets=[k for k in data if focus-start in data[k][1:]]
                assert len(targets)==(6 if title=='Six edges' else 5), (title, targets)
            observed = {k.split()[0]: v for k, v in data.items()}
            if name == 'switch':
                at = focus-start
                if 'OE4' in observed:
                    if title == 'An unsupported command':
                        assert observed['OE4']==[0]
                    else:
                        assert observed['OE4'][:2]==[0,at]
                else:
                    assert sample(observed['UO0'],at)==1
                    assert all(at in values[1:] for label,values in observed.items() if label!='UO0')
            if name=='arbitration':
                slot = focus - start
                drives = [t for t in observed['OE0'][1:] if t >= slot]
                assert drives == ([slot, slot+120] if title=='Lost at ID0' else [])
            if name=='usb_control':
                assert [t+start for t in observed['UO3'][1:]] == [205534,206674,209076,215016,220941,222081]
            if name=='i2c_target':
                assert observed['OE5'] == [0,focus-start,208189-start]
            if name=='ps2_host':
                assert focus-start in observed['PAD3'][1:]
            if name=='fsk_rx':
                rises = observed['UO1'][1+observed['UO1'][0]::2]
                if title=='Good block':
                    valid = observed['UO3']
                    assert valid == [0, focus-start-5, focus-start+76]
                    assert rises[-1] == valid[2]
                    rises = [t for t in rises if valid[1] <= t < valid[2]]
                    assert rises == [focus-start+10*i for i in range(8)]
                    bits = observed['UO2']
                    assert int(''.join(str(bits[0] ^ (sum(t<=at for t in bits[1:])%2)) for at in rises),2)==0x96
                else:
                    assert not rises and observed['UO3']==[0]
            if name == 'eeprom':
                scl, sda = observed['PAD3'], observed['PAD5']
                assert scl[0] == sda[0] == 1
                if focus == 266625:
                    assert i2c_cells(observed, 5)[1] == [(b, 0) for b in bytes.fromhex('a4 01 9c 47 01')]
                    assert len(observed['OE5'][1:]) == 10
                    assert scl[-1] == focus-start and sda[-1] == scl[-1]+1500
                else:
                    first, cells = i2c_cells(observed, 3)
                    assert first == focus-start and cells == [(0xad, 0), (0x36, 0), (0xad, 1)]
            if name == 'curtain':
                at = focus - start
                if focus == 201530:
                    assert observed['UI5'] == [0, at-310, at]
                    assert observed['OE4'] == [0, at-306, at+4500]
                else:
                    assert observed['UO1'] == [1, at-11, at+21, at+53, at+82]
                    assert observed['UI3'] == [0, at+80, at+167]
            if name == 'usb_enum':
                at = focus - start
                if focus == 742532:
                    assert observed['UO6'] == [1] and observed['OE5'] == observed['OE7'] == [0]
                else:
                    assert observed['UO6'] == [1, at, at+1720]
                    assert observed['OE7'] == [0, at+1600, at+1680]
                    if focus == 629332:
                        first_report = observed['OE5']
                    if focus == 651972:
                        assert observed['OE5'] == first_report
            if name == 'ledger':
                at = focus - start
                assert observed['OE4'][:2] == [0, at-15]
                assert observed['OE2'] == [0, at-7, at-7+(160 if focus == 489598 else 96)]
                if focus == 489598:
                    assert observed['OE0'] == [0] and observed['PAD0'] == [1]
                else:
                    assert observed['OE0'][:2] == [0, at]
                    for k, byte in enumerate((0xdc, 0x1a)):
                        t = at + k*352 + 16
                        bits = [sample(observed['PAD0'], t+32*i) for i in range(10)]
                        assert bits == [0] + [(byte >> i) & 1 for i in range(8)] + [1]
            if name == 'usb_retry':
                slot = focus-start
                replies = {202280: [0x0cb4, 0x4c02], 209203: [0x6c00, 0x0d02], 216089: [0x2608]}
                assert observed['UO3'] == ([0] if focus == 216089 else [0, slot, slot+19*60])
                # Each host POP starts 96 clocks after the previous one.
                for i, expected in enumerate(replies[focus]):
                    first = slot + 1390 + 96*i
                    reply = observed['UO0']
                    assert sum(sample(reply, first+4*j) << (17-j) for j in range(18)) == expected
                    assert sample(reply, first+75) == 1
            if name == 'recovery':
                assert observed['UI3'] == observed['UI5']
                if focus == 414914:
                    ninth = focus-start
                    eighth = ninth-1601
                    assert observed['UI3'] == [1, eighth-6, eighth+18, ninth-6, ninth+18]
                    assert observed['UO1'] == [1, eighth, eighth+9]
                    assert observed['UO4'] == [1, eighth, eighth+9, ninth, ninth+9]
                else:
                    assert observed['UI3'] == observed['UO4'] == [1]
                    assert observed['UO1'] == [1] + [focus-start+96*i+d for i in range(9) for d in (0, 9)]
            if name == 'live_memory':
                assert observed['OE5'][1] == focus-start
                assert i2c_cells(observed, 2)[1] == [(0xad, 0), (0x36, 1)]
                common = {k:v for k,v in observed.items() if k != 'UO0'}
                if focus == 233506:
                    assert observed['UO0'] == [1]
                    quiet = common
                else:
                    assert common == quiet and observed['UO0'][:2] == [0, 267313-start]
            cases.append(dict(name=name, title=title, detail=desc, wave=data, rate=speeds.pop(),
                              start=start, end=stop, cursor=focus))
    return json.dumps(cases, separators=(',',':'))
