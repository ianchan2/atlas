# Arbitrate all eight bits of the actual payload, MSB first.
# contest returns RX bit 0 set on survival, clear on loss.
.lane F
.pin A UIO3
.pin B UIO5

bit1:
    X_PAYLOAD
    ANDI 0x80
    CALL contest
    J1 bit2
    LDX 1
    JMP lost
bit2:
    X_PAYLOAD
    ANDI 0x40
    CALL contest
    J1 bit3
    LDX 2
    JMP lost
bit3:
    X_PAYLOAD
    ANDI 0x20
    CALL contest
    J1 bit4
    LDX 3
    JMP lost
bit4:
    X_PAYLOAD
    ANDI 0x10
    CALL contest
    J1 bit5
    LDX 4
    JMP lost
bit5:
    X_PAYLOAD
    ANDI 0x08
    CALL contest
    J1 bit6
    LDX 5
    JMP lost
bit6:
    X_PAYLOAD
    ANDI 0x04
    CALL contest
    J1 bit7
    LDX 6
    JMP lost
bit7:
    X_PAYLOAD
    ANDI 0x02
    CALL contest
    J1 bit8
    LDX 7
    JMP lost
bit8:
    X_PAYLOAD
    ANDI 0x01
    CALL contest
    J1 won
    LDX 8
lost:
    RX_X
    HALT                  # No more polling or driving.

won:
    LDX 0                 # Last fall +47
    PIN A LOW 12          # +48
    PIN A HIGH 1          # +60
    RX_X
    HALT

contest:
    WAIT A LOW 8
    JXZ zero              # +4, taken costs two ticks.
    DELAY 22              # +5
    TAKE B MSB 1          # +27 reads physical +24.
    J1 held
    RET                   # Loss, both pins already released.
held:
    DELAY 13              # +30 to +43
    RET                   # +43, caller tests RX at +45.
zero:
    DELAY 10              # +6
    PIN B LOW 24          # +16
    PIN B HIGH 1          # +40
    LDX 1
    RX_X
    RET                   # +43, same timing as a surviving one.
