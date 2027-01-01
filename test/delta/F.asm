.lane F
# Delta strobe. The two UIO3 match times differ by the pulse width.
# Equal low bytes require exactly 256 ticks in the range 224..288.
WAIT UIO3 LOW 8
STAMP
X_TLO
RX_X
WAIT UIO3 HIGH 6
STAMP
X_TLO
X_XOR_RX
JXZ sample
PLOAD 0
RX_X
HALT                    # r+10, bad width returns the old snapshot

sample:
DELAY 54                # r+9, wait for the center of the first cell
receive:
TAKE UIO3 MSB 22        # r+63+24i, samples the pad at r+60+24i
LOOP 8 receive
PLOAD 0                 # r+254, RX now holds all eight new bits
X_XOR_RX                # X = previous XOR new
JXZ unchanged
PAYLOAD                 # TX = opaque station label
DELAY 62
PIN UIO5 LOW 16         # r+320, sink the start bit
station:
SEND UIO5 MSB 14        # r+336+16i
LOOP 8 station
TX_X                    # r+463, fill final loop's spare tick
delta:
SEND UIO5 MSB 14        # r+464+16i
LOOP 8 delta
X_RX                    # r+591, leave the last mask bit in place
PSTORE 0                # r+592, release, commit and return the new byte
unchanged:
HALT                    # r+258, no output and no store needed
