# Retry ledger, edge service 5. R is private byte 0. Launch clears CRC.
.lane A
CALL read
ADDI 255
JXZ one
ADDI 255
JXZ two
ADDI 255
JXZ three
ADDI 255
JXZ four
HALT

four:
CALL read
three:
CALL read
two:
CALL read
one:
CALL read
CALL read             # S
JXZ zero_seq
XORI 1
JXZ one_seq
HALT

# Choose the receipt operation before C, but validate C on every path.
zero_seq:
PLOAD 0
ANDI 128
JXZ duplicate
CALL read
X_CRC_LO
JXZ update_zero
HALT
update_zero:
PLOAD 0
X_XOR_RX
ANDI 127
DELAY 1
JMP reply

one_seq:
PLOAD 0
ANDI 128
JXZ fresh
JMP duplicate
fresh:
CALL read
X_CRC_LO
JXZ update_one
HALT
update_one:
PLOAD 0
X_XOR_RX
ANDI 127
XORI 128
JMP reply

duplicate:
CALL read
X_CRC_LO
JXZ replay
HALT
replay:
PLOAD 0
DELAY 5

# Every valid path reaches here at C start + 327 internal ticks.
reply:
DELAY 32
RX_X
TX_X
RESET_CODEC
CRC8 7
CRC8 6
CRC8 5
CRC8 4
CRC8 3
CRC8 2
CRC8 1
CRC8 0
CALL send_byte
X_CRC_LO
TX_X
X_RX                  # Restore R for the final store.
CALL send_byte
PSTORE 0

# Pull low for 0. Release for 1. 288 + 57 + RET + 3 + CALL = 352.
send_byte:
PIN UIO0 LOW 32
SEND UIO0 LSB 32
SEND UIO0 LSB 32
SEND UIO0 LSB 32
SEND UIO0 LSB 32
SEND UIO0 LSB 32
SEND UIO0 LSB 32
SEND UIO0 LSB 32
SEND UIO0 LSB 32
PIN UIO0 HIGH 57
RET

# Re-lock to each start. Sample data at offsets 48..272, stop at 304.
# A bad stop ends this job normally so the next edge can still launch.
read:
WAIT UI4 LOW 2
DELAY 47
TAKE UI4 LSB 32
TAKE UI4 LSB 32
TAKE UI4 LSB 32
TAKE UI4 LSB 32
TAKE UI4 LSB 32
TAKE UI4 LSB 32
TAKE UI4 LSB 32
TAKE UI4 LSB 31
X_RX
TAKE UI4 MSB 1
J1 good_stop
HALT
good_stop:
RX_X
CRC8 7
CRC8 6
CRC8 5
CRC8 4
CRC8 3
CRC8 2
CRC8 1
CRC8 0
RET
