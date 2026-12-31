# B replacement: double the bit rate and return CRC-8 instead.
# Framing and the host's one-byte result contract stay the same.
.lane B
.pin rxin UI5
.pin txout UIO4
WAIT rxin LOW 256
DELAY 44
TEST rxin LOW 90
bits:
    TAKE rxin LSB 88
    LOOP 8 bits
DELAY 1
TEST rxin HIGH 1
X_RX
CRC8 7
CRC8 6
CRC8 5
CRC8 4
CRC8 3
CRC8 2
CRC8 1
CRC8 0
X_CRC_LO
TX_X
DELAY 123
PIN txout LOW 90
response:
    SEND txout LSB 88
    LOOP 8 response
DELAY 1
PIN txout HIGH 90
HALT
