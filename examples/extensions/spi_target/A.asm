# SPI target, single-byte register. Dedicated MISO parks high.
# 02 dd writes slot 0. 03 xx returns slot 0. 06 mm sets the next mode.
# The cumulative XOR masks in the command decoder are 3, 2, 6.
.lane A 1
.pin sclk UI4
.pin mosi UIO0
.pin miso UO1

# The second slot starts at zero. A mode change survives rising CS.
    SLOT_LOAD 1
    JXZ mode0
    XORI 1
    JXZ mode1
    XORI 3
    JXZ mode2
    JMP mode3

# Mode 0: CPOL=0, CPHA=0. Sample on rising.
mode0:
    TEST sclk LOW 1
    CALL rx0
    X_RX
    XORI 3
    JXZ read0
    XORI 1
    JXZ write0
    XORI 4
    JXZ config0
    HALT

rx0:
    WAIT sclk HIGH 4
    TAKE mosi MSB 1
    WAIT sclk LOW 4
    LOOP 8 rx0
    RET
write0:
    CALL rx0
    X_RX
    SLOT_STORE 0
config0:
    CALL rx0
    X_RX
    ANDI 3
    SLOT_STORE 1
read0:
    SLOT_LOAD 0
    TX_X
tx0:
    SEND miso MSB 1
    WAIT sclk HIGH 4
    WAIT sclk LOW 4
    LOOP 8 tx0
    HALT

# Mode 1: CPOL=0, CPHA=1. Sample on falling.
mode1:
    TEST sclk LOW 1
    CALL rx1
    X_RX
    XORI 3
    JXZ read1
    XORI 1
    JXZ write1
    XORI 4
    JXZ config1
    HALT

rx1:
    WAIT sclk HIGH 4
    WAIT sclk LOW 4
    TAKE mosi MSB 1
    LOOP 8 rx1
    RET
write1:
    CALL rx1
    X_RX
    SLOT_STORE 0
config1:
    CALL rx1
    X_RX
    ANDI 3
    SLOT_STORE 1
read1:
    SLOT_LOAD 0
    TX_X
tx1:
    WAIT sclk HIGH 4
    SEND miso MSB 1
    WAIT sclk LOW 4
    LOOP 8 tx1
    HALT

# Mode 2: CPOL=1, CPHA=0. Sample on falling.
mode2:
    TEST sclk HIGH 1
    CALL rx2
    X_RX
    XORI 3
    JXZ read2
    XORI 1
    JXZ write2
    XORI 4
    JXZ config2
    HALT

rx2:
    WAIT sclk LOW 4
    TAKE mosi MSB 1
    WAIT sclk HIGH 4
    LOOP 8 rx2
    RET
write2:
    CALL rx2
    X_RX
    SLOT_STORE 0
config2:
    CALL rx2
    X_RX
    ANDI 3
    SLOT_STORE 1
read2:
    SLOT_LOAD 0
    TX_X
tx2:
    SEND miso MSB 1
    WAIT sclk LOW 4
    WAIT sclk HIGH 4
    LOOP 8 tx2
    HALT

# Mode 3: CPOL=1, CPHA=1. Sample on rising.
mode3:
    TEST sclk HIGH 1
    CALL rx3
    X_RX
    XORI 3
    JXZ read3
    XORI 1
    JXZ write3
    XORI 4
    JXZ config3
    HALT

rx3:
    WAIT sclk LOW 4
    WAIT sclk HIGH 4
    TAKE mosi MSB 1
    LOOP 8 rx3
    RET
write3:
    CALL rx3
    X_RX
    SLOT_STORE 0
config3:
    CALL rx3
    X_RX
    ANDI 3
    SLOT_STORE 1
read3:
    SLOT_LOAD 0
    TX_X
tx3:
    WAIT sclk LOW 4
    SEND miso MSB 1
    WAIT sclk HIGH 4
    LOOP 8 tx3
    HALT
