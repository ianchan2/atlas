# One queued job per lane. At 90 MHz, 180 ticks = 2 us.
# The long waits align the demonstration with B's optional live readback.
.pinmap 0

# A: dedicated mode-0 target, one request byte followed by one reply.
# The controller holds select for all 16 bits. A sends FF then CRC-8.
.lane A
.pin cs UI3
.pin sck UI4
.pin mosi UIO0
.pin miso UO1
WAIT cs LOW 256
request:
    WAIT sck HIGH 4
    TAKE mosi MSB 1
    WAIT sck LOW 4
    LOOP 8 request
X_RX
CRC8 7
CRC8 6
CRC8 5
CRC8 4
CRC8 3
CRC8 2
CRC8 1
CRC8 0
X_CRC_LO
TX_X
reply:
    SEND miso MSB 1
    WAIT sck HIGH 4
    WAIT sck LOW 4
    LOOP 8 reply
WAIT cs HIGH 4
HALT

# B: 500 kbaud 8N1, separate RX and open-drain TX.
# Reject a bad stop before driving TX. Return the complement on the wire.
.lane B
.pin rxin UI5
.pin txout UIO4
WAIT rxin LOW 256
DELAY 89
TEST rxin LOW 180
bits:
    TAKE rxin LSB 178
    LOOP 8 bits
DELAY 1
TEST rxin HIGH 1
X_RX
XORI 0xff
TX_X
DELAY 266
PIN txout LOW 180
response:
    SEND txout LSB 178
    LOOP 8 response
DELAY 1
PIN txout HIGH 180
HALT

# C: I2C controller. START, 52 write, ACK, queued byte, ACK, STOP.
# Open drain. Fixed 225 low, 225 high. Peer never stretches SCL.
.lane C
.pin scl UIO6
.pin sda UIO7
DELAY 4096
DELAY 4096
DELAY 4063
BYTE 0xa4
PIN sda LOW 135
address:
    PIN scl LOW 45
    SEND sda MSB 180
    PIN scl HIGH 223
    LOOP 8 address
DELAY 1
PIN scl LOW 45
PIN sda HIGH 180
PIN scl HIGH 90
TEST sda LOW 134
PAYLOAD
data:
    PIN scl LOW 45
    SEND sda MSB 180
    PIN scl HIGH 223
    LOOP 8 data
DELAY 1
PIN scl LOW 45
PIN sda HIGH 180
PIN scl HIGH 90
TEST sda LOW 135
PIN scl LOW 45
PIN sda LOW 180
PIN scl HIGH 135
PIN sda HIGH 135
HALT

# D: 1x quadrature. Report Y at eight falling X edges and mirror it.
# X uses UI and Y uses UIO. TAKE one tick after WAIT aligns their samples.
.lane D
.pin phase_x UI6
.pin phase_y UIO2
.pin direction UO7
event:
    WAIT phase_x LOW 256
    TAKE phase_y MSB 1
    J1 reverse
    PIN direction LOW 1
    JMP next_edge
reverse:
    PIN direction HIGH 1
next_edge:
    WAIT phase_x HIGH 16
    LOOP 8 event
HALT

# E: Manchester, 250 kbit/s. Bit then inverse. The codec issue
# supplies tick 180 of each trailing half, RX_X on the last one.
.lane E
.pin line UO5
DELAY 4096
DELAY 4096
DELAY 4096
DELAY 3032
X_PAYLOAD
MANCHESTER 7
SEND line MSB 180
SEND line MSB 179
MANCHESTER 6
SEND line MSB 180
SEND line MSB 179
MANCHESTER 5
SEND line MSB 180
SEND line MSB 179
MANCHESTER 4
SEND line MSB 180
SEND line MSB 179
MANCHESTER 3
SEND line MSB 180
SEND line MSB 179
MANCHESTER 2
SEND line MSB 180
SEND line MSB 179
MANCHESTER 1
SEND line MSB 180
SEND line MSB 179
MANCHESTER 0
SEND line MSB 180
SEND line MSB 179
RX_X
HALT

# F: Clause 22 management read, PHY 1, register 2. Two result slots.
# Push-pull clock, open-drain MDIO. Idle high via the fixture pull-ups.
.lane F 2
.pin mdc UIO3
.pin mdio UIO5
DELAY 4096
DELAY 4096
DELAY 4004
MODE mdc PP1
PIN mdc HIGH 8
preamble1:
    PIN mdc LOW 45
    PIN mdc HIGH 43
    LOOP 16 preamble1
DELAY 1
preamble2:
    PIN mdc LOW 45
    PIN mdc HIGH 43
    LOOP 16 preamble2
# 01 10 00001 00010 sent MSB first, then one released turnaround bit.
# The first packed octet is 01100000. The next seven bits are 1000101.
BYTE 0x60
header:
    PIN mdc LOW 15
    SEND mdio MSB 30
    PIN mdc HIGH 43
    LOOP 8 header
BYTE 0x8a
tail:
    PIN mdc LOW 15
    SEND mdio MSB 30
    PIN mdc HIGH 43
    LOOP 7 tail
DELAY 1
# The peer takes over for the second turnaround bit and the two octets.
PIN mdc LOW 45
PIN mdc HIGH 12
TEST mdio LOW 33
high_byte:
    PIN mdc LOW 45
    PIN mdc HIGH 12
    TAKE mdio MSB 31
    LOOP 8 high_byte
NEXT
low_byte:
    PIN mdc LOW 45
    PIN mdc HIGH 12
    TAKE mdio MSB 31
    LOOP 8 low_byte
DELAY 1
MODE mdc Z
MODE mdc OD
HALT
