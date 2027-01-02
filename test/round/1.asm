# XOR one to four framed bytes. The ninth capture shifts the flag
# out of RX. X starts at zero and accumulates each completed byte.
.lane F
.pin A UIO3
.pin B UIO5

group:
    CAP A LOW B EDGE 8
    J1 more
    JMP last
more:
    CALL accumulate
    LOOP 3 group

# Three continuations imply one final group. Consume its flag.
    CAP A LOW B EDGE 2
last:
    CALL accumulate
    TX_X                  # Last fall +7, after XOR and RET.
    RX_X
    DELAY 23
    PIN A LOW 8           # +32
    PIN A HIGH 8          # +40
    SEND B MSB 16         # +48 through +175
    SEND B MSB 16
    SEND B MSB 16
    SEND B MSB 16
    SEND B MSB 16
    SEND B MSB 16
    SEND B MSB 16
    SEND B MSB 16
    HALT                  # +176 releases B.

# No inner LOOP. CALL and RET preserve the active group loop.
accumulate:
    CAP A LOW B EDGE 2
    CAP A LOW B EDGE 2
    CAP A LOW B EDGE 2
    CAP A LOW B EDGE 2
    CAP A LOW B EDGE 2
    CAP A LOW B EDGE 2
    CAP A LOW B EDGE 2
    CAP A LOW B EDGE 2
    X_XOR_RX              # +4
    RET                   # +5, resume caller at +7
