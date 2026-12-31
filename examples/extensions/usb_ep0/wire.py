"""Peer and independent observer. Line samples are in D- (bit 0), D+ (bit 1) order."""
from dataclasses import dataclass

BIT = 40
J, K, SE0, SE1 = 1, 2, 0, 3
SETUP, OUT, IN, DATA0, DATA1, ACK = 0x2D, 0xE1, 0x69, 0xC3, 0x4B, 0xD2
NAMES = {SETUP: 'SETUP', OUT: 'OUT', IN: 'IN', DATA0: 'DATA0', DATA1: 'DATA1', ACK: 'ACK'}


def need(ok, *why):
    if not ok:
        raise ValueError(*why)


def encode(pid, body=b'', damage=''):
    """Serialize from the protocol fields. Reflected CRC, low bit first."""
    def bits(x, n=8):
        return f'{x:0{n}b}'[::-1]

    if pid in (IN, SETUP, OUT):
        data, width = bits(body, 11), 5
    elif pid in (DATA0, DATA1):
        data, width = ''.join(bits(b) for b in body), 16
    else:
        need(pid == ACK and not body, 'unknown handshake')
        data, width = '', 0
    if width:
        reg = mask = (1 << width)-1
        for bit in data:
            feedback = (reg & 1) ^ int(bit)
            reg >>= 1
            if feedback:
                reg ^= {5: 0x14, 16: 0xA001}[width]
        data += bits(reg ^ mask ^ (damage == 'crc'), width)
    raw = '00000001' + bits(pid ^ (damage == 'pid')) + data
    level, levels = J, bytearray()
    for bit in raw.replace('111111', '1111110'):
        if bit == '0':
            level = 3-level
        levels.append(level)
    if damage == 'se1':
        levels[13] = SE1
    if damage == 'sync':
        levels[3] = K
    if damage == 'absent':
        return b''
    return bytes(levels) + (b'\0\1' if damage == 'eop' else b'\0\0\1')


@dataclass(frozen=True)
class Packet:
    pid: int
    data: bytes = b''
    address: int = 0
    ep: int = 0
    stuff: int = 0

    def display(self):
        if self.pid in (IN, SETUP, OUT):
            return f'{NAMES[self.pid]}@{self.address}.{self.ep}'
        if self.pid == ACK:
            return 'ACK'
        return NAMES[self.pid] + '/' + (self.data.hex().upper() or 'ZLP')


def decode(sample):
    """Check every tick. Unstuff NRZI and divide protected fields including check bits."""
    need(sample and sample != b'\1'*len(sample), 'absent')
    levels = sample[::BIT]
    need(len(sample) == len(levels)*BIT and all(
        sample[k*BIT:(k+1)*BIT] == bytes([v])*BIT for k, v in enumerate(levels)), 'cadence')
    need(levels[-3:] == b'\0\0\1' and SE0 not in levels[:-3], 'EOP')
    need(SE1 not in levels, 'SE1')
    need(levels[:8] == bytes((2, 1, 2, 1, 2, 1, 2, 2)), 'SYNC')
    last, ones, stuff, stream = J, 0, 0, []
    for level in levels[:-3]:
        bit = int(level == last)
        last = level
        if ones == 6:
            need(not bit, 'stuff')
            ones = 0
            stuff += 1
        else:
            stream.append(bit)
            ones = (ones+1)*bit
    need(ones != 6, 'stuff')
    need(len(stream) >= 16 and len(stream) % 8 == 0, 'length')
    raw = bytes(sum(bit << i for i, bit in enumerate(stream[k:k+8]))
                for k in range(8, len(stream), 8))
    pid = raw[0]
    need(pid >> 4 == (15 ^ (pid & 15)) and pid in NAMES, 'PID')
    if pid == ACK:
        need(len(raw) == 1, 'length')
        return Packet(pid)
    token = pid in (OUT, SETUP, IN)
    need(len(raw) == 3 if token else 3 <= len(raw) <= 11, 'length')
    width, poly, residue = (5, 0x25, 0x0C) if token else (16, 0x18005, 0x800D)
    value = (1 << width)-1
    for bit in stream[16:]:
        value = (value << 1) ^ (bit << width)
    while value.bit_length() > width:
        value ^= poly << (value.bit_length()-1-width)
    need(value == residue, f'CRC{width}')
    if token:
        return Packet(pid, address=raw[1] & 127, ep=(raw[1] >> 7) | ((raw[2] & 7) << 1),
                      stuff=stuff)
    return Packet(pid, raw[1:-2], stuff=stuff)
