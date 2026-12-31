"""Check assembled affine FCS constants against 506 independent CRC evaluations."""
import struct
import sys
from pathlib import Path
from zlib import crc32


def recover(words):
    # A seed LDX / RX_X plus eight groups. Match all opcodes, branch targets
    # and peer bit masks before taking the XOR immediate from each group.
    for pc in range(256-50+1):
        if words[pc] >> 8 != 0xc1 or words[pc+1] != 0xc013:
            continue
        deltas = []
        for k in range(8):
            j = pc+2+6*k
            row = words[j:j+6]
            if row != (0xc603, 0xc300 | (1 << k), 0xb400 | (j+6),
                       0xc012, 0xc200 | (row[4] & 255), 0xc013):
                break
            deltas.append(row[4] & 255)
        if len(deltas) == 8:
            yield words[pc] & 255, deltas


def evaluate(blocks, peer):
    for seed, table in blocks:
        for bit, mask in enumerate(table):
            if peer & (1 << bit):
                seed ^= mask
        yield seed


def audit(image):
    if len(image) != 3078 or image[:6] != bytes.fromhex('6ad888881100'):
        raise ValueError('wrong profile')
    mac, ip = bytes.fromhex('020000000001'), bytes.fromhex('c0000201')
    for lane in (2, 3):
        words = struct.unpack_from('>256H', image, 6+lane*512)
        blocks = list(recover(words))
        if len(blocks) != 4:
            raise ValueError('fold blocks', lane, len(blocks))
        for peer in range(2, 255):
            other_mac = mac[:-1] + bytes([peer])
            other_ip = ip[:-1] + bytes([peer])
            if lane == 2:
                head = b'\xff'*6 + other_mac
                fields = other_mac + other_ip + bytes(6) + ip
            else:
                head = other_mac + mac
                fields = mac + ip + other_mac + other_ip
            packet = head + bytes.fromhex('080600010800060400') + bytes([lane-1]) + fields + bytes(18)
            if bytes(evaluate(blocks, peer)) != crc32(packet).to_bytes(4, 'little'):
                raise ValueError('incorrect FCS coefficients', lane, peer)
    print('PASS assembled RX and TX coefficients for all 253 peer IDs (static check)')


if __name__ == '__main__':
    audit(Path(sys.argv[1]).read_bytes())
