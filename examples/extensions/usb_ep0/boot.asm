.pinmap 0
.lane A
.pin DM UI3
.pin DP UI4
# Each job starts with a token. RX holds its line-coded PID.
CALL sync_rx
CALL match
X_RX
CRC_LO_X
PLOAD 0
ANDI 128
JXZ default
LDX 0x6A
CALL match
LDX 0xA7
CALL match
JMP token
default:
CALL aa
LDX 0xA5
CALL match
DELAY 1
token:
CALL eop
X_CRC_LO
XORI 0x4E
JXZ in
XORI 0x1E
JXZ out
XORI 0x22
JXZ setup
.BAD_COMMAND
# OUT with a DATA1 ZLP terminates the read. Allow a retry.
out:
PLOAD 0
ANDI 126
XORI 4
JXZ status
XORI 14
JXZ status
.BAD_COMMAND
status:
CALL sync_rx
LDX 0x36
CALL match
CALL aa
CALL aa
CALL eop
PLOAD 0
ANDI 128
ADDI 5
DELAY 7
JMP reply
# SETUP + DATA0. A new valid setup replaces any previous transfer.
setup:
CALL sync_rx
LDX 0x28
CALL match
CALL match
LDX 0xAB
X_XOR_RX
JXZ get
XORI 1
JXZ address
.BAD_COMMAND
# SET_ADDRESS 5 on address 0 only.
address:
PLOAD 0
ANDI 128
JXZ set
.BAD_COMMAND
set:
LDX 0x6A
CALL match
LDX 0x6A
CALL match
CALL aa
CALL aa
CALL aa
CALL aa
CALL aa
LDX 0xCF
CALL match
LDX 0xAC
CALL match
CALL eop
LDX 127
DELAY 2
JMP reply
# GET_DESCRIPTOR, device index 0, wLength = 8 or 18.
get:
DELAY 3
LDX 0x15
CALL match
LDX 0x55
CALL match
CALL aa
CALL aa
CALL aa
CALL match
LDX 0xDA
X_XOR_RX
JXZ full
XORI 0x6F
JXZ short
.BAD_COMMAND
short:
LDX 0x55
CALL match
LDX 0xCF
CALL match
LDX 0x64
CALL match
CALL eop
PLOAD 0
ANDI 128
ADDI 3
JMP reply
full:
CALL aa
LDX 0xAF
CALL match
LDX 0x60
CALL match
CALL eop
PLOAD 0
ANDI 128
ADDI 7
DELAY 4
# RX preserves the next state while sending ACK.
reply:
RX_X
DELAY 60
CALL sync_tx
LDX 0xD8
CALL tx
DELAY 2
CALL finish
X_RX
PSTORE 0
# IN. Advance the cursor only after a valid ACK on the receive pins.
in:
PLOAD 0
# 3 and 7 select the same prefix. Masking bit 2 maps short status 4 to 0.
ANDI 123
XORI 3
JXZ first
XORI 11
JXZ second
XORI 1
JXZ third
XORI 114
JXZ zlp
.BAD_COMMAND
zlp:
DELAY 54
CALL sync_tx
LDX 0x36
CALL tx
CALL tx_aa
CALL tx_aa
JMP end_data
first:
DELAY 60
CALL sync_tx
LDX 0x36
CALL tx
LDX 0xDA
CALL tx
CALL tx_55
CALL tx_55
LDX 0x2A
CALL tx
CALL tx_aa
CALL tx_aa
CALL tx_aa
LDX 0xB5
CALL tx
LDX 0xE6
CALL tx
LDX 0x10
CALL tx
JMP end_data
second:
DELAY 58
CALL sync_tx
LDX 0x28
CALL tx
LDX 0x0F
CALL tx
LDX 0x92
CALL tx
LDX 0xA0
CALL tx
LDX 0x8C
CALL tx
CALL tx_aa
LDX 0xD5
CALL tx
CALL tx_55
CALL tx_55
LDX 0x2C
CALL tx
LDX 0x34
CALL tx
JMP extra
third:
DELAY 56
CALL sync_tx
LDX 0x36
CALL tx
CALL tx_aa
CALL tx_55
LDX 0xFD
CALL tx
LDX 0x05
CALL tx
DELAY 2
extra:
DELAY 8
MASK UO 7 5 1
DELAY 31
end_data:
CALL finish
CALL sync_rx
LDX 0xD8
CALL match
CALL eop
PLOAD 0
ADDI 1
RX_X
PSTORE 0
# Compare 8 D- levels with X (0 selects capture only), always check D+.
sync_rx:
WAIT DM LOW 8
DELAY 10
LDX 0x54
JMP match
aa:
LDX 0xAA
match:
JMP sample
again:
DELAY 10
sample:
TAKE DM MSB 1
J1 j
TEST DP HIGH 24
JMP repeat
j:
TEST DP LOW 25
repeat:
LOOP 8 again
compare:
JXZ ok
X_XOR_RX
JXZ ok
.BAD_COMMAND
ok:
RET
eop:
TEST DM LOW 1
TEST DP LOW 39
TEST DM LOW 1
TEST DP LOW 39
TEST DM HIGH 1
TEST DP LOW 17
RET
finish:
DELAY 6
MASK UO 7 4 1
DELAY 79
MASK UO 7 5 1
DELAY 39
MASK UO 7 1 1
RET
# Shift eight D- levels from CRC_HI (polynomial 0), drive DM/DP/OE together.
tx_55:
LDX 0x55
CRC_HI_X
JMP test_bit
sync_tx:
LDX 0x54
JMP tx
tx_aa:
LDX 0xAA
tx:
CRC_HI_X
JMP test_bit
more:
DELAY 7
test_bit:
X_CRC_HI
ANDI 128
JXZ k
DELAY 1
MASK UO 7 5 1
JMP step
k:
MASK UO 7 6 3
step:
CRCP 0
DELAY 23
LOOP 8 more
RET
.lane B
# 230 groups of 16 pulses, folding one bit per pulse with CRC8.
X_PAYLOAD
CRC_LO_X
LDX 230
pulse:
PIN UO4 LOW 4
CRC8 0
PIN UO4 HIGH 5
LOOP 16 pulse
ADDI 255
JXZ done
JMP pulse
done:
X_CRC_LO
RX_X
HALT
.lane C
HALT
.lane D
HALT
.lane E
HALT
.lane F
HALT
