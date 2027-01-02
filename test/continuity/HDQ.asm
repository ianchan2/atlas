# HDQ8, address 0x2D. UIO5 is the I2C target's SDA. One clock = 125 ns.
# Arm once per completed transaction. Enter via BREAK. The controller
# releases the line between bits. X preserves RX across the second probe.
.lane F 1
.pin HDQ UIO5
WAIT HDQ LOW 48
DELAY 1527
release:
TEST HDQ LOW 1
WAIT HDQ HIGH 48

command:
WAIT HDQ LOW 48
DELAY 519
TAKE HDQ LSB 1       # High 65 us after falling edge means one
X_RX
DELAY 798
TAKE HDQ MSB 1       # Still low at 165 us implies a longer pulse
J1 cmd_bit
JMP restart

cmd_bit:
RX_X
LOOP 8 command
X_RX
XORI 0x2D
JXZ read
XORI 0x80
JXZ write
LDX 0                # Ignore other registers
RX_X
HALT

write:
WAIT HDQ LOW 48
DELAY 519
TAKE HDQ LSB 1
X_RX
DELAY 798
TAKE HDQ MSB 1
J1 data_bit
JMP restart

data_bit:
RX_X
LOOP 8 write
X_RX
PSTORE 0             # The eighth complete bit is the commit point

restart:
DELAY 204            # Confirm BREAK near 191 us, then reacquire all 8 bits
JMP release

read:
PLOAD 0
RX_X
TX_X
DELAY 348            # Response time includes the R/W cell
send_bit:
PIN HDQ LOW 1
DELAY 319
SEND HDQ LSB 1       # One releases at 40 us, zero at 120 us
DELAY 639
PIN HDQ HIGH 1
DELAY 717
LOOP 8 send_bit      # 210 us between falling edges
HALT
