# One dummy byte per challenge. No response until both framing tests succeed.
.lane B
.pin request UI5
.pin reply UO4
WAIT request LOW 256
DELAY 29
TEST request LOW 60
receive:
TAKE request LSB 58
LOOP 8 receive
DELAY 1
TEST request HIGH 1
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
DELAY 78
PIN reply LOW 60
send:
SEND reply LSB 58
LOOP 8 send
DELAY 1
PIN reply HIGH 60
HALT
