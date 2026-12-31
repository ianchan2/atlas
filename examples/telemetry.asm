# Four reservations per observation. Two input bytes plus two check octets.
# A samples a synchronous sensor. UO1 is low while armed for a pair.
.lane A 4
  PIN UO1 LOW 1
first:
  CAP UI3 HIGH UI4 EDGE 16
  LOOP 8 first
  NEXT
second:
  CAP UI3 HIGH UI4 EDGE 16
  LOOP 8 second
  NEXT
  NEXT
  HALT

# Convert the signed sample to offset binary and keep the seven-bit field.
.lane B 4
.deadline 12
  PIN UO4 LOW 1
  X_PAYLOAD
  XORI 0x80
  RX_X
  NEXT
  X_PAYLOAD
  ANDI 0xfe
  RX_X
  NEXT
  NEXT
  HALT

# Merge an external event from UI7 into bit zero of the second byte.
.lane C 4
.deadline 12
  PIN UO6 LOW 1
  X_PAYLOAD
  RX_X
  NEXT
  TAKE UI7 MSB 1
  X_PAYLOAD
  X_XOR_RX
  RX_X
  NEXT
  NEXT
  HALT

# Append CRC16 (1021, init zero, high byte first).
# Test input UI6 deliberately corrupts the low CRC bit when high.
.lane D 4
.deadline 35
  PIN UO7 LOW 1
digest:
  X_PAYLOAD
  CRC16 7
  CRC16 6
  CRC16 5
  CRC16 4
  CRC16 3
  CRC16 2
  CRC16 1
  CRC16 0
  RX_X
  NEXT
  LOOP 2 digest
  X_CRC_HI
  RX_X
  NEXT
  TAKE UI6 MSB 1
  X_CRC_LO
  X_XOR_RX
  RX_X
  HALT

# Check all four octets before publishing. Reject unconditionally at the deliberate trap.
.lane E 4
  PIN UO5 LOW 1
check:
  X_PAYLOAD
  CRC16 7
  CRC16 6
  CRC16 5
  CRC16 4
  CRC16 3
  CRC16 2
  CRC16 1
  CRC16 0
  RX_X
  JLAST verify
  NEXT
  JMP check
verify:
  X_CRC_LO
  JXZ high
reject:
  .BAD_COMMAND
  HALT
high:
  X_CRC_HI
  JXZ accept
  JMP reject
accept:
  HALT

# Frame active low on UIO5. UIO3 begins driven low.
# Each bit occupies 16 clocks, including an optional stuffed zero.
# Keep codec state across NEXT boundaries. Echo all four octets.
.lane F 4
.pin line UIO3
  MODE line PP0
  PIN line LOW 1
  PIN UIO5 LOW 1
octet:
  X_PAYLOAD
bit7:
  STUFF_NRZI 7
  SEND line MSB 12
  J1 extra7
  JMP bit6
extra7:
  DELAY 2
  SEND line MSB 15
bit6:
  STUFF_NRZI 6
  SEND line MSB 12
  J1 extra6
  JMP bit5
extra6:
  DELAY 2
  SEND line MSB 15
bit5:
  STUFF_NRZI 5
  SEND line MSB 12
  J1 extra5
  JMP bit4
extra5:
  DELAY 2
  SEND line MSB 15
bit4:
  STUFF_NRZI 4
  SEND line MSB 12
  J1 extra4
  JMP bit3
extra4:
  DELAY 2
  SEND line MSB 15
bit3:
  STUFF_NRZI 3
  SEND line MSB 12
  J1 extra3
  JMP bit2
extra3:
  DELAY 2
  SEND line MSB 15
bit2:
  STUFF_NRZI 2
  SEND line MSB 12
  J1 extra2
  JMP bit1
extra2:
  DELAY 2
  SEND line MSB 15
bit1:
  STUFF_NRZI 1
  SEND line MSB 12
  J1 extra1
  JMP bit0
extra1:
  DELAY 2
  SEND line MSB 15
bit0:
  STUFF_NRZI 0
  SEND line MSB 6
  J1 extra0
  JMP publish
extra0:
  DELAY 8
  SEND line MSB 9
publish:
  RX_X
  JLAST finish
  NEXT
  JMP octet
finish:
  DELAY 4
  MODE line Z
  HALT
