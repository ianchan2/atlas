# B replacement. GameCube Joybus device ID, 90 MHz, one queued status byte.
# The console and device share a pulled-up wire. HIGH always releases it.
.lane B
.pin bus UIO4
WAIT bus LOW 256
DELAY 55
# Expect 00 MSB first. Test offsets 56, 225 and 393 of each 450-tick cell.
command:
    TEST bus LOW 169
    TEST bus LOW 168
    TEST bus HIGH 111
    LOOP 8 command
DELAY 1
# Require the console's stop one before the first drive.
TEST bus LOW 169
TEST bus HIGH 168
TEST bus HIGH 56
# Each device bit sinks for 90, sends its value for 180 and releases for 90.
# On bit 8 the LOOP falls through. The next byte load fills the spare tick.
BYTE 0x09
device:
    PIN bus LOW 90
    SEND bus MSB 180
    PIN bus HIGH 88
    LOOP 8 device
BYTE 0x00
flags:
    PIN bus LOW 90
    SEND bus MSB 180
    PIN bus HIGH 88
    LOOP 8 flags
PAYLOAD
status:
    PIN bus LOW 90
    SEND bus MSB 180
    PIN bus HIGH 88
    LOOP 8 status
X_PAYLOAD
# Stop one. Return the transmitted status via POP.
PIN bus LOW 90
PIN bus HIGH 256
RX_X
DELAY 13
HALT
