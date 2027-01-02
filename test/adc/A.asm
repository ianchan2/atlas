# Mode 3, map 0. UI3 falling starts the listener. UI3 high aborts it.
# One command per selection. Only the final validated write changes state.
.lane A
.pin SCLK UI4
.pin MOSI UIO0
.pin MISO UO1

# Allow a long lead-in before the first low half-cycle.
WAIT SCLK LOW 256
CALL receive
XORI 0x49
JXZ read09
X_RX
XORI 0x4A
JXZ read0a
X_RX
XORI 0x69
JXZ read29
X_RX
XORI 0x6A
JXZ read2a
X_RX
XORI 0x09
JXZ write09
X_RX
XORI 0x0A
JXZ write0a
X_RX
XORI 0x29
JXZ write29
X_RX
XORI 0x2A
JXZ write2a
HALT

read09:
LDX 0x80
CALL emit
SLOT_LOAD 0
JMP reply
read0a:
LDX 0x80
CALL emit
SLOT_LOAD 1
JMP reply
read29:
LDX 0x80
CALL emit
LDX 0
CALL emit
SLOT_LOAD 2
JMP reply
read2a:
LDX 0x80
CALL emit
LDX 0
CALL emit
SLOT_LOAD 3

reply:
CALL emit
X_CRC_LO
CALL emit
HALT

# Latch the byte before updating the CRC, including for the CRC itself.
emit:
TX_X
CRC8 7
CRC8 6
CRC8 5
CRC8 4
CRC8 3
CRC8 2
CRC8 1
CRC8 0
send_bit:
WAIT SCLK LOW 2
SEND MISO MSB 1
WAIT SCLK HIGH 2
LOOP 8 send_bit
RET

write09:
CALL receive
XORI 0x80
JXZ low09
HALT
low09:
CALL receive
CALL verify
# At the agreed cadence a following byte would have started by now.
DELAY 40
TAKE SCLK MSB 1
J1 end0
HALT
end0:
SLOT_SEND 0

write0a:
CALL receive
XORI 0x80
JXZ low0a
HALT
low0a:
CALL receive
CALL verify
# At the agreed cadence a following byte would have started by now.
DELAY 40
TAKE SCLK MSB 1
J1 end1
HALT
end1:
SLOT_SEND 1

write29:
CALL receive
XORI 0x80
JXZ mid29
HALT
mid29:
CALL receive
JXZ low29
HALT
low29:
CALL receive
CALL verify
# At the agreed cadence a following byte would have started by now.
DELAY 40
TAKE SCLK MSB 1
J1 end2
HALT
end2:
SLOT_SEND 2

write2a:
CALL receive
XORI 0x80
JXZ mid2a
HALT
mid2a:
CALL receive
JXZ low2a
HALT
low2a:
CALL receive
CALL verify
# At the agreed cadence a following byte would have started by now.
DELAY 40
TAKE SCLK MSB 1
J1 end3
HALT
end3:
SLOT_SEND 3

# WAIT sees UI4 two ticks late. TAKE sees UIO0 three ticks late.
# Their one-tick issue spacing samples data at the physical rise.
receive:
WAIT SCLK LOW 2
WAIT SCLK HIGH 2
TAKE MOSI MSB 1
LOOP 8 receive
X_RX
CRC8 7
CRC8 6
CRC8 5
CRC8 4
CRC8 3
CRC8 2
CRC8 1
CRC8 0
RET

# After CRC8 processing the high half of the codec is spare.
# Save the low data byte there while RX shifts in the wire CRC.
verify:
CRC_HI_X
check_bit:
WAIT SCLK LOW 2
WAIT SCLK HIGH 2
TAKE MOSI MSB 1
LOOP 8 check_bit
X_CRC_LO
X_XOR_RX
JXZ valid
HALT
valid:
X_CRC_HI
RET
