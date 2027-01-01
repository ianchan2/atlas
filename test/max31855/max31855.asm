# 60 MHz core, 2.5 MHz SCK. Push four dummy bytes to A per word.
.pinmap 0
.lane A 4
.deadline 796
.pin CS UO1
.pin SCK UO2
.pin FAULT UO3
.pin SO UI3

# CALL takes two ticks. Each return leaves four ticks of SCK low.
PIN CS LOW 10
CALL read_byte
NEXT                 # D31..D24
DELAY 1
CALL read_byte
X_RX                 # Save D23..D16 in X, including fault at bit 0.
NEXT                 # D23..D16
CALL read_byte
NEXT                 # D15..D8
DELAY 1
CALL read_byte       # D7..D0 remains in RX.
TX_X
DELAY 3
PIN CS HIGH 1
SEND FAULT LSB 12    # Drive only D16, keeping the duration data independent.
PIN FAULT LOW 1
HALT

read_byte:
PIN SCK HIGH 2
TAKE SO MSB 10       # UI3 reaches the instruction two clocks after the pad.
PIN SCK LOW 10
LOOP 7 read_byte
DELAY 1              # LOOP fall-through costs one tick instead of two.
PIN SCK HIGH 2
TAKE SO MSB 10
PIN SCK LOW 6        # 6 here + 2 RET + 4 caller = 12.
RET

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
