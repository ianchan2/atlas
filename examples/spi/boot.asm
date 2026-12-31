.pinmap 0
# SPI mode 0 target. Link arm reserves A and B. Slots survive each new select.
.lane A 1
.pin sclk UI4
.pin mosi UIO0
.pin miso UO1

# Command must be 0000001x. Its final bit selects write or read.
prefix:
    WAIT sclk HIGH 4
    TEST mosi LOW 1
    WAIT sclk LOW 4
    LOOP 6 prefix
    WAIT sclk HIGH 4
    TEST mosi HIGH 1
    WAIT sclk LOW 4
    WAIT sclk HIGH 4
    TAKE mosi MSB 1
    WAIT sclk LOW 4
    J1 read

# Eight shifts discard the command bit. Only the terminal store commits.
write:
    WAIT sclk HIGH 4
    TAKE mosi MSB 1
    WAIT sclk LOW 4
    LOOP 8 write
    X_RX
    SLOT_STORE 0

read:
    SLOT_LOAD 0
    TX_X
shift:
    SEND miso MSB 1
    WAIT sclk HIGH 4
    WAIT sclk LOW 4
    LOOP 8 shift
    HALT
.lane B
HALT
.lane C
HALT
.lane D
HALT
.lane E
HALT
.lane F
HALT
