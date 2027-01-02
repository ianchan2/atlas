.lane F
.pin A UIO3

# Sample at physical fall +20. A short pulse reads high, a long one low.
# Each sample shifts left into RX. All four bits are inverted.
capture:
WAIT A LOW 16
DELAY 19
TAKE A MSB 1
WAIT A HIGH 2
LOOP 4 capture

# On the final short pulse WAIT matches at fall +24, on a long at +39.
# After LOOP falls through J1 issues at rise +14 or +5 respectively.
J1 aligned
DELAY 10
aligned:
# Rise +16 in either case. Save the nibble before destructive shifting.
X_RX
XORI 15
RX_X
DELAY 13

# First cell starts at rise +32. Both paths reach shift at cell +28.
cell:
PIN A LOW 1
J1 wide
DELAY 6
PIN A HIGH 18
JMP shift
wide:
DELAY 17
PIN A HIGH 8
shift:
# The high bit sampled into RX is immaterial to the remaining low bits.
TAKE A LSB 2
LOOP 4 cell
RX_X
HALT
