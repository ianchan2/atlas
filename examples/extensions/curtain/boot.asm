# Curtain Call. Cold boot, then arm_listener() with UI3 high and UI5 low.
.pinmap 0
.lane A
cue:
WAIT UI4 HIGH 1
TAKE UIO0 MSB 1
WAIT UI4 LOW 1
LOOP 8 cue
X_RX
CRC8 7
CRC8 6
CRC8 5
CRC8 4
CRC8 3
CRC8 2
CRC8 1
CRC8 0
CRC_HI_X             # Save the cue above the computed check byte.
check:
WAIT UI4 HIGH 1
TAKE UIO0 MSB 1
WAIT UI4 LOW 1
LOOP 8 check
X_CRC_LO
X_XOR_RX
JXZ valid
BYTE 0xE1
JMP reply
valid:
STATUS_LOAD
ANDI 0x10            # Tail valid means both pending positions occupied.
JXZ room
BYTE 0xE2
JMP reply
room:
BYTE 0xAC
reply:
SEND UO1 MSB 1
WAIT UI4 HIGH 2      # Long gap before reply clock 1.
WAIT UI4 LOW 1
LOOP 8 reply
JXZ publish          # Only AC leaves X zero. Wait through the last fall.
HALT
publish:
X_CRC_HI
SLOT_SEND 0

.lane B
PIN UIO4 LOW 4       # Open drain from launch.
X_PAYLOAD
TX_X
PIN UO4 LOW 240
first:
SEND UO4 LSB 238
LOOP 8 first
DELAY 1              # Last LOOP falls through in one tick.
PIN UO4 HIGH 238
XORI 0xFF
TX_X
PIN UO4 LOW 240
second:
SEND UO4 LSB 238
LOOP 8 second
DELAY 1
PIN UO4 HIGH 240
PIN UIO4 HIGH 4
HALT

.lane C
HALT
.lane D
HALT
.lane E
HALT
.lane F
HALT
