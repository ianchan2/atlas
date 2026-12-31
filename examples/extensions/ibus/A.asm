.lane A 1
# FlySky iBus temperature sensor 1, SENS at 60 MHz, one poll per job.
# UIO0 starts released in open-drain mode. No writes before validation.
CALL receive
LDX 4
X_XOR_RX
JXZ command
reject:
LDX 0
RX_X
HALT

command:
CALL receive
X_RX
CRC_HI_X             # Temporary byte for the command
XORI 0x81
JXZ accepted
XORI 0x10            # Compare original command with 0x91
JXZ accepted
XORI 0x30            # Compare original command with 0xA1
JXZ accepted
JMP reject

accepted:
X_CRC_HI
ADDI 4
XORI 0xff            # Low request check byte, no possible carry
CALL receive
X_XOR_RX
JXZ high_check
JMP reject
high_check:
CALL receive
LDX 0xff
X_XOR_RX
JXZ respond
JMP reject

respond:
X_CRC_HI
RX_X                 # Publish the command at HALT and echo it via TX_RX
XORI 0x81
JXZ discover
XORI 0x10
JXZ identify

# Measurement = 0x0200 + payload. Sum = 0xA9 + payload.
# The carry threshold is 87. Below 128, test bit 7 after adding 41.
# All three paths reach save_high in 11 ticks.
X_PAYLOAD
ANDI 128
JXZ small
DELAY 3
JMP carry
small:
X_PAYLOAD
ADDI 41
ANDI 128
JXZ no_carry
carry:
LDX 0xfe
JMP save_high
no_carry:
LDX 0xff
DELAY 1
save_high:
CRC_LO_X             # Save high reply check byte
X_PAYLOAD
ADDI 0xa9
XORI 0xff            # Low reply check byte
DELAY 4096
DELAY 2130
BYTE 6
CALL transmit
TX_RX
CALL transmit
PAYLOAD
CALL transmit
BYTE 2
CALL transmit
TX_X
CALL transmit
X_CRC_LO
TX_X
CALL transmit
HALT

discover:
DELAY 4096
DELAY 2146
BYTE 4
CALL transmit
TX_RX
CALL transmit
BYTE 0x7a            # 65535 - (4 + 0x81)
CALL transmit
BYTE 0xff
CALL transmit
HALT

identify:
DELAY 4096
DELAY 2144
BYTE 6
CALL transmit
TX_RX
CALL transmit
BYTE 1
CALL transmit
BYTE 2
CALL transmit
BYTE 0x65            # 65535 - (6 + 0x91 + 1 + 2)
CALL transmit
BYTE 0xff
CALL transmit
HALT

# Resynchronize on every start. Issue offsets from synchronized start
# are 260 for start validation, 781 + 521*i for data, 4948 for stop.
receive:
WAIT UIO0 LOW 20
DELAY 259
TEST UIO0 LOW 1
DELAY 520
take_bit:
TAKE UIO0 LSB 256
DELAY 263
LOOP 8 take_bit
TEST UIO0 HIGH 1
RET

# From start to next start, 5209 ticks with one TX load (5210 with two).
transmit:
PIN UIO0 LOW 256
DELAY 265
send_bit:
SEND UIO0 LSB 256
DELAY 263
LOOP 8 send_bit
PIN UIO0 HIGH 256
DELAY 260
RET
