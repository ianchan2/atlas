.pinmap 0
# A and B emit identical job strobes. Only B consumes its results locally.
.lane A
PIN UO1 LOW 7
X_PAYLOAD
RX_X
HALT

.lane B
PIN UO4 LOW 7
X_PAYLOAD
RX_X
HALT

.lane C
HALT

.lane D
TEST UI6 HIGH 1
HALT

# Alternative for an expected refusal. Return a normal byte even on LOW.
.page 1
TAKE UI6 MSB 1
J1 accepted
LDX 2
RX_X
HALT
accepted:
LDX 0
RX_X
HALT

# Independent progress indicator while D is stopped.
.lane E
PIN UO5 LOW 128
PIN UO5 HIGH 128
PIN UO5 LOW 128
X_PAYLOAD
RX_X
HALT

.lane F
X_PAYLOAD
RX_X
HALT
