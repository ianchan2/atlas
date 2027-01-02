# Stuff first, then NRZI encode. X retains the received byte
# while each codec step replaces RX with the extra-symbol flag.
.lane F
.pin A UIO3
.pin B UIO5

    LDX 1
    LINE_X                # Released line, zero consecutive ones.
read:
    CAP A LOW B EDGE 8
    LOOP 8 read
    X_RX                  # Last fall +5
    DELAY 39              # +6
    STUFF_NRZI 7          # +45
    CALL emit             # +46, first SEND at +48
    STUFF_NRZI 6
    CALL emit
    STUFF_NRZI 5
    CALL emit
    STUFF_NRZI 4
    CALL emit
    STUFF_NRZI 3
    CALL emit
    STUFF_NRZI 2
    CALL emit
    STUFF_NRZI 1
    CALL emit
    STUFF_NRZI 0
    CALL emit

# Same three-tick tail as STUFF_NRZI and CALL between symbols.
    RX_X
    DELAY 2
    MASK UIO 3 1 8        # Simultaneously release A and pull B low.
    DELAY 4
    HALT                  # Release B after 12 ticks.

# Relative to first SEND, RET issues at +19 or +43. Its two
# ticks and the caller's three complete the final 24-tick cell.
emit:
    SEND A MSB 18
    J1 extra              # +18, fall through at +19 or jump to +20
    RET
extra:
    DELAY 4
    SEND A MSB 19         # +24, including a final stuffed zero
    RET
