# Capture all four pairs, including the rest of a malformed job.
# The eight bits stay in RX while X tests each two-bit field.
.lane F
.pin A UIO3
.pin B UIO5

pair:
    CAP A LOW B EDGE 8
    CAP A HIGH B EDGE 1
    LOOP 4 pair

# Reject a masked field if it equals zero (00) or the mask (11).
# On the legal path every conditional falls through in one tick.
    X_RX                  # Last rise +5
    ANDI 0xC0
    JXZ invalid
    XORI 0xC0
    JXZ invalid
    X_RX
    ANDI 0x30
    JXZ invalid
    XORI 0x30
    JXZ invalid
    X_RX
    ANDI 0x0C
    JXZ invalid
    XORI 0x0C
    JXZ invalid
    X_RX
    ANDI 0x03
    JXZ invalid
    XORI 0x03
    JXZ invalid

    DELAY 47              # +25
    MASK UIO 3 0 8        # +72, pull A and B low together.
    DELAY 8
    HALT                  # +88, release both pins together.

invalid:
    LDX 0xFF
    RX_X
    HALT
