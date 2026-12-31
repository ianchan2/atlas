# Classical CAN, base identifier 0x403, one host byte.
# One bit = 120 ticks. At t+93 TAKE sees UIO0 sampled at t+90.
# Transmit calls return at t+116, leaving two caller ticks
# before the next two-tick CALL. A stuff bit adds exactly 120.
.lane A 1
.pin bus UIO0
    LDX 0x8B
    POLY_HI_X
    LDX 0x32
    POLY_LO_X
    LDX 0xFF
    RX_X
    WAIT UI3 LOW 8      # synchronous fixture launch
    TEST bus HIGH 1
    CALL dominant       # SOF
    DELAY 2
    CALL arbitrate      # ID10
    J1 win10
    JMP lost10
win10:
    DELAY 1
    CALL dominant       # ID9..2
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL arbitrate      # ID1
    J1 win1
    JMP lost1
win1:
    DELAY 1
    CALL arbitrate      # ID0
    J1 win0
    JMP lost0
win0:
    DELAY 1
    CALL dominant       # RTR, IDE, r0, DLC 0001
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL dominant
    DELAY 2
    CALL recessive
    PAYLOAD
    DELAY 1
    CALL data_bit       # queued byte, MSB first
    DELAY 2
    CALL data_bit
    DELAY 2
    CALL data_bit
    DELAY 2
    CALL data_bit
    DELAY 2
    CALL data_bit
    DELAY 2
    CALL data_bit
    DELAY 2
    CALL data_bit
    DELAY 2
    CALL data_bit
    X_CRC_HI
    TX_X
    CALL crc_bit        # 15 left-aligned bits, freeze remainder
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    X_CRC_LO
    TX_X
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 2
    CALL crc_bit
    DELAY 4
    PIN bus HIGH 213    # CRC delimiter and into ACK slot
    TAKE bus MSB 1
    J1 no_ack
    LDX 0
    DELAY 115
    JMP tail
no_ack:
    DELAY 24
    PIN bus LOW 1       # active error flag, starting after ACK slot
    DELAY 719
    PIN bus HIGH 1
    DELAY 1319
    LDX 1
    RX_X
    HALT

# Recessive ID bits only. For this fixed ID even a loss cannot
# finish a run of five here. Fold the actual bus bit into CRC.
arbitrate:
    PIN bus HIGH 93
    TAKE bus MSB 1
    X_RX
    CRCP 0
    DELAY 17
    RET

dominant:
    PIN bus LOW 91
    JMP sample
recessive:
    PIN bus HIGH 91
    JMP sample
data_bit:
    SEND bus MSB 91
    JMP sample
crc_bit:
    SEND bus MSB 93
    TAKE bus MSB 3
    X_RX
    DELAY 1
    JMP runs
sample:
    TAKE bus MSB 5
    X_RX
    CRCP 0
runs:
    ANDI 31
    JXZ five_low
    XORI 31
    JXZ five_high
    DELAY 10
    RET
five_low:
    DELAY 17
    PIN bus HIGH 93
    TAKE bus MSB 21
    RET
five_high:
    DELAY 15
    PIN bus LOW 93
    TAKE bus MSB 21
    RET

# Arbitration lost. Remain released. Clock the remaining logical
# identifier bits, enforce a base one-byte header, then take the
# 8 data and 15 CRC bits. Receive calls return at t+118.
# Stuff symbols never enter the CRC.
lost10:
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
lost1:
    CALL observe
lost0:
    CALL require0
    CALL require0
    CALL require0
    CALL require0
    CALL require0
    CALL require0
    CALL require1
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    CALL observe
    X_CRC_HI
    JXZ check_low
    JMP reject
check_low:
    X_CRC_LO
    JXZ delimiter
    JMP reject
delimiter:
    DELAY 89
    TAKE bus MSB 1
    J1 ack
    JMP reject
ack:
    DELAY 24
    PIN bus LOW 120
    PIN bus HIGH 90
    LDX 2
    JMP tail
tail:
    TEST bus HIGH 118   # ACK delimiter and seven EOF samples
    LOOP 8 tail
    DELAY 268           # through three-bit intermission
    RX_X
    HALT
reject:
    LDX 3
    RX_X
    HALT
require0:
    DELAY 93
    TAKE bus MSB 1
    J1 reject
    DELAY 1
    JMP fold
require1:
    DELAY 93
    TAKE bus MSB 1
    J1 one
    JMP reject
one:
    JMP fold
observe:
    DELAY 93
    TAKE bus MSB 5
fold:
    X_RX
    CRCP 0
    ANDI 31
    JXZ expect_high
    XORI 31
    JXZ expect_low
    DELAY 12
    RET
expect_high:
    DELAY 110
    TAKE bus MSB 1
    J1 good
    JMP reject
expect_low:
    DELAY 108
    TAKE bus MSB 1
    J1 reject
    DELAY 1
good:
    DELAY 20
    RET
