# SPDX-License-Identifier: Apache-2.0
# Single-wire TMC2209 register subset. One host credit arms one datagram.
# 60 MHz, 500 kbaud 8N1. UIO0 is released until a checked read.
.lane A
.pin BUS UIO0

CALL receive
CALL feed
XORI 5
JXZ sync
JMP reject
sync:
CALL receive
CALL feed
XORI 1              # Node 1
JXZ addressed
JMP reject
addressed:
CALL receive
CALL feed
JXZ read             # GCONF
XORI 6
JXZ read             # IOIN
X_RX
XORI 0x80
JXZ write            # GCONF, low byte only

reject:
LDX 0xee
RX_X
HALT

write:
CALL receive
CALL feed
JXZ second
JMP reject
second:
CALL receive
CALL feed
JXZ third
JMP reject
third:
CALL receive
CALL feed
JXZ fourth
JMP reject
fourth:
CALL receive
CALL feed
# CRC8 used the low half. Keep the proposed value in the free high half
# while the last wire byte shifts into RX. No private state has changed.
CRC_HI_X
CALL receive
X_CRC_LO
X_XOR_RX
JXZ commit
JMP reject
commit:
LDX 0x57             # W
RX_X
X_CRC_HI
PSTORE 0

read:
X_RX
CRC_HI_X             # Save register index over CRC reception
CALL receive
X_CRC_LO
X_XOR_RX
JXZ answer
JMP reject
answer:
X_CRC_HI
RESET_CODEC
JXZ config
# Both paths launch 18 bit times after the final request start bit.
# One refill tick distinguishes these paths.
DELAY 994
MODE BUS PP0
LDX 5
CALL send
LDX 255
CALL send
LDX 6
CALL send
LDX 0x21
CALL send
LDX 0
CALL send
LDX 0
CALL send
LDX 4               # Fixed IOIN with MS1 high
CALL send
X_CRC_LO
CALL send
JMP finish
config:
DELAY 993
MODE BUS PP0
LDX 5
CALL send
LDX 255
CALL send
LDX 0
CALL send
LDX 0
CALL send
LDX 0
CALL send
LDX 0
CALL send
PLOAD 0
CALL send
X_CRC_LO
CALL send
DELAY 2
finish:
LDX 0x52             # R
RX_X
DELAY 488            # Release four bit times after the last stop bit
MODE BUS Z
MODE BUS OD          # Clear the data latch while released
HALT

receive:
WAIT BUS LOW 8
DELAY 59
TEST BUS LOW 120
sample:
TAKE BUS LSB 118
LOOP 8 sample
DELAY 1
TEST BUS HIGH 1
RET

feed:
X_RX
CRC8 0
CRC8 1
CRC8 2
CRC8 3
CRC8 4
CRC8 5
CRC8 6
CRC8 7
RET

send:
TX_X
CRC8 0
CRC8 1
CRC8 2
CRC8 3
CRC8 4
CRC8 5
CRC8 6
CRC8 7
PIN BUS LOW 120
data:
SEND BUS LSB 118
LOOP 8 data
DELAY 1
# 106 plus RET (2), next load (1), CALL (2), TX_X (1) and eight CRC steps
PIN BUS HIGH 106
RET
