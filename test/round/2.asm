.lane F
.pin A UIO3
.pin B UIO5

# CAP appends B at the synchronized falling edge. J1 issues at fall +4.
CAP A LOW B EDGE 16
J1 read

# Eight shifts discard the operation bit. Job launch zeroed the CRC.
data:
CAP A LOW B EDGE 4
LOOP 8 data
X_RX
CRC8 7
CRC8 6
CRC8 5
CRC8 4
CRC8 3
CRC8 2
CRC8 1
CRC8 0
# CRC8 cleared the high half. Save the proposal there after the last step.
CRC_HI_X
check:
CAP A LOW B EDGE 4
LOOP 8 check

# The received CRC has displaced the proposal in RX. Final fall +5.
X_CRC_LO
X_XOR_RX
JXZ accept
# Fall +8. A rejected proposal has no store.
LDX 0x5A
RX_X
DELAY 30
PIN A LOW 8
PIN A HIGH 1
HALT

accept:
# Fall +9. Restore the proposal to X after forming the receipt in RX.
LDX 0xA5
RX_X
X_CRC_HI
DELAY 28
PIN A LOW 24
PIN A HIGH 1
PSTORE 2

read:
# Operation fall +6. Keep RX intact while TX shifts out the stored byte.
PLOAD 2
RX_X
TX_X
DELAY 31
SEND B MSB 16
SEND B MSB 16
SEND B MSB 16
SEND B MSB 16
SEND B MSB 16
SEND B MSB 16
SEND B MSB 16
SEND B MSB 16
PIN B HIGH 1
HALT
