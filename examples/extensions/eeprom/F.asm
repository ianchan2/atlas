# Two-byte page on lane F. Queue payloads 0 1 2 3 4 before every START.
.lane F 1
.pin SCL UIO3
.pin SDA UIO5

X_PAYLOAD
JXZ header
PLOAD 5
XORI 0xff
JXZ skip
XORI 1
JXZ publish          # 0xfe means job 3 already saw STOP
CALL ack             # acknowledge the preceding job's last byte
PIN SDA HIGH 1
X_PAYLOAD
XORI 1
JXZ first
XORI 3
JXZ second
JMP boundary

skip:
HALT

header:
TEST SCL HIGH 1
WAIT SDA LOW 32
TEST SCL HIGH 1
CALL octet
X_RX
XORI 0xa4
JXZ addressed
JMP finished
addressed:
CALL ack
PIN SDA HIGH 1
CALL octet
JRXZ pointer
X_RX
XORI 1
JXZ pointer
JMP finished
pointer:
X_RX
PSTORE 5

# The controller keeps data stable across the falling edge.
# 10 is repeated START. 00 and 11 have the first data bit in RX[0].
first:
CAP SCL HIGH SDA EDGE 16
CAP SCL LOW SDA EDGE 16
X_RX
XORI 2
JXZ restart
seven:
CAP SCL HIGH SDA EDGE 16
LOOP 7 seven
JMP stage

second:
CALL octet
JMP stage

# After two data bytes accept either STOP or a third byte.
# After three require STOP. Bound the high-phase observation.
boundary:
CAP SCL HIGH SDA EDGE 16
J1 leading_one
observe:
TAKE SCL MSB 1
J1 still_high
JMP leading_zero
still_high:
TAKE SDA MSB 1
J1 saw_stop
DELAY 20
LOOP 16 observe
WAIT SDA HIGH 1
saw_stop:
TEST SCL HIGH 1
X_PAYLOAD
XORI 4
JXZ publish
LDX 0xfe
RX_X
PSTORE 5

leading_zero:
X_PAYLOAD
XORI 3
JXZ zero_ok
TEST SCL HIGH 1     # unexpected fourth byte
JMP finished
zero_ok:
RX_X                 # restore the first data bit, zero
JMP seven
leading_one:
X_PAYLOAD
XORI 3
JXZ seven
TEST SDA LOW 1      # expected STOP setup
JMP finished

# Internal CRC low register is byte scratch. Save the data while computing
# (pointer XOR byte-index parity) and branching to the inactive pair.
stage:
X_RX
CRC_LO_X
PLOAD 5
RX_X
X_PAYLOAD
XORI 1
ANDI 1
X_XOR_RX
RX_X
PLOAD 4
JXZ bank_b
J1 slot_one
X_CRC_LO
RX_X
PSTORE 0
slot_one:
X_CRC_LO
RX_X
PSTORE 1
bank_b:
J1 slot_three
X_CRC_LO
RX_X
PSTORE 2
slot_three:
X_CRC_LO
RX_X
PSTORE 3

publish:
PLOAD 4
XORI 1
RX_X
PSTORE 4

restart:
CALL octet
X_RX
XORI 0xa5
JXZ read
JMP finished
read:
PLOAD 5
CRC_LO_X
CALL ack             # retain ACK through the first SEND if MSB = 0
fetch:
PLOAD 4
JXZ read_a
X_CRC_LO
JXZ read_two
PLOAD 3
JMP transmit
read_two:
PLOAD 2
JMP transmit
read_a:
X_CRC_LO
JXZ read_zero
PLOAD 1
JMP transmit
read_zero:
PLOAD 0
transmit:
TX_X
send_bit:
SEND SDA MSB 1
WAIT SCL HIGH 16
WAIT SCL LOW 16
LOOP 8 send_bit
PIN SDA HIGH 1
CAP SCL HIGH SDA EDGE 16
J1 nack
X_CRC_LO
XORI 1
CRC_LO_X
WAIT SCL LOW 16
JMP fetch
nack:
WAIT SCL LOW 16
WAIT SCL HIGH 16
TEST SDA LOW 1
WAIT SDA HIGH 16
TEST SCL HIGH 1

# Also used for unrecognized addresses and out-of-range pointers.
finished:
LDX 0xff
RX_X
PSTORE 5

octet:
CAP SCL HIGH SDA EDGE 16
LOOP 8 octet
RET

ack:
WAIT SCL LOW 16
PIN SDA LOW 1
WAIT SCL HIGH 16
WAIT SCL LOW 16
RET
