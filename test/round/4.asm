.lane F
.pin A UIO3
.pin B UIO5

# RX retains the incremented count. X counts down during the train.
PLOAD 4
ADDI 1
RX_X
WAIT A LOW 16
WAIT A HIGH 2
# The synchronized rise matched at rise +3.
DELAY 44

event:
# The first event starts at rise +48. Each pulse spans two phases.
PIN B LOW 16
PIN A LOW 16
PIN B HIGH 16
PIN A HIGH 1
ADDI 255
JXZ done
# At event +51. Delay and JMP refill put the next event at +96.
DELAY 43
JMP event

done:
X_RX
PSTORE 4
