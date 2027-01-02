.lane F
.pin A UIO3
.pin B UIO5

# X starts at zero. RX's bottom two bits hold continue and route.
token:
CAP A LOW B EDGE 16
DELAY 11
TAKE B MSB 1
# CAP caught the fall, TAKE sampled physical +12, J1 issues at +16.
J1 route_b

# Route 0 starts here at +17.
DELAY 19
PIN A LOW 16
PIN A HIGH 1
JMP sent

route_b:
# Route 1 starts here at +18. Count only B echoes.
ADDI 1
DELAY 17
PIN B LOW 16
PIN B HIGH 1

sent:
# Discard route by shifting right. The new top bit is irrelevant.
TAKE B LSB 1
J1 token
RX_X
HALT
