# Single-data-line FSI ping relay. Queue one zero per frame.
.lane A
.pin RXCLK UI3
.pin RXD UI4
.pin TXCLK UO1
.pin TXD UIO0

# Capture exactly eight bits per field, MSB first, on alternating edges.
# A longer poll on the first falling edge accommodates the initial idle.
CAP RXCLK LOW RXD EDGE 2
CAP RXCLK HIGH RXD EDGE 1
prefix:
CAP RXCLK LOW RXD EDGE 1
CAP RXCLK HIGH RXD EDGE 1
LOOP 3 prefix
X_RX
XORI 0xF9
JXZ middle
JMP reject

middle:
CAP RXCLK LOW RXD EDGE 1
CAP RXCLK HIGH RXD EDGE 1
LOOP 4 middle
X_RX
CRC_LO_X             # Scratch only. No CRC on a ping.
ANDI 0xF0
JXZ suffix
JMP reject

suffix:
CAP RXCLK LOW RXD EDGE 1
CAP RXCLK HIGH RXD EDGE 1
LOOP 4 suffix
X_RX
XORI 0x6F
JXZ relay
reject:
LDX 0xFF
RX_X
HALT

# Each data setup precedes its clock edge by eight ticks.
# At each pair boundary, LOOP takes two ticks or one plus the byte load.
relay:
X_CRC_LO
BYTE 0xF9
start_pair:
SEND TXD MSB 8
PIN TXCLK LOW 8
SEND TXD MSB 8
PIN TXCLK HIGH 6
LOOP 4 start_pair
TX_X
tag_pair:
SEND TXD MSB 8
PIN TXCLK LOW 8
SEND TXD MSB 8
PIN TXCLK HIGH 6
LOOP 4 tag_pair
BYTE 0x6F
end_pair:
SEND TXD MSB 8
PIN TXCLK LOW 8
SEND TXD MSB 8
PIN TXCLK HIGH 6
LOOP 4 end_pair
RX_X
HALT
