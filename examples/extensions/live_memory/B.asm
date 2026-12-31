# 8N1, 1 Mbaud at 60 MHz, open drain. Return the transmitted byte.
.lane B
X_PAYLOAD
XORI 0x00       # replacement changes only this operand to 0xff
RX_X
TX_X
PIN UIO4 LOW 60
data:
SEND UIO4 LSB 58
LOOP 8 data
DELAY 1
PIN UIO4 HIGH 60
HALT
