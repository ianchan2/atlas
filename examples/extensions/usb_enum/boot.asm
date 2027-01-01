.pinmap 0
.lane A
.pin DM UI3
.pin DP UI4
# B validates the token. A captures its PID and decodes B's pulse width.
CALL sync_rx
CALL match
X_RX
CRC_LO_X
DELAY 644
CALL eop
TEST UIO0 LOW 20
TAKE UIO0 MSB 1
J1 ep0
# A long grant always denotes an interrupt IN. Keep its toggle
# separate from the control cursor and its outstanding status.
PLOAD 0
ANDI 128
JXZ bad
CRC_HI_X
PLOAD 0
ANDI 64
JXZ data0
BYTE 29
DELAY 18
JMP emit
data0:
BYTE 28
DELAY 17
JMP emit
ep0:
X_CRC_LO
XORI 0x4e
JXZ in0
XORI 0x1e
JXZ out
XORI 0x22
JXZ setup
bad:
.BAD_COMMAND
# Low five bits select a packet. Code 31 sends a status ZLP.
in0:
PLOAD 0
ANDI 31
JXZ bad
XORI 31
JXZ zlp
ANDI 3
JXZ final
DELAY 12
JMP direct
zlp:
DELAY 15
direct:
PLOAD 0
TX_X
emit:
CALL command
CALL sync_rx
LDX 0xd8
CALL match
DELAY 3
CALL eop
X_CRC_HI
JXZ advance
PLOAD 0
XORI 64
JMP save
advance:
PLOAD 0
ADDI 1
save:
RX_X
PSTORE 0
# After the last packet the host may repeat IN or go directly to OUT.
# The final ACK need not reach us. Set bit 5, retaining the whole cursor.
final:
DELAY 13
PLOAD 0
TX_X
CALL command
PLOAD 0
ANDI 223
ADDI 32
JMP save
out:
PLOAD 0
ANDI 32
JXZ bad
PLOAD 0
ANDI 31
JXZ bad
XORI 31
JXZ bad
status:
CALL sync_rx
LDX 0x36
CALL match
CALL aa
CALL aa
DELAY 3
CALL eop
PLOAD 0
ANDI 192
DELAY 45
JMP ack
# SETUP + DATA0
setup:
CALL sync_rx
LDX 0x28
CALL match
CALL match
LDX 0xab
X_XOR_RX
JXZ get
XORI 1
JXZ set
.BAD_COMMAND
get:
LDX 0x15
CALL match
LDX 0x55
CALL match
CALL match
LDX 0xaa
X_XOR_RX
JXZ device
XORI 0x80
JXZ config
.BAD_COMMAND
device:
CALL aa
CALL aa
CALL match
LDX 0xb5
X_XOR_RX
JXZ short_device
XORI 0x6f
JXZ full_device
.BAD_COMMAND
short_device:
LDX 0x55
CALL match
LDX 0xcf
CALL match
LDX 0x64
CALL match
CALL eop
PLOAD 0
ANDI 192
ADDI 3
DELAY 44
JMP ack
full_device:
LDX 0xaa
CALL match
LDX 0xaf
CALL match
LDX 0x60
CALL match
CALL eop
PLOAD 0
ANDI 192
ADDI 5
DELAY 42
JMP ack
config:
CALL aa
CALL aa
CALL match
LDX 0x4a
X_XOR_RX
JXZ short_config
XORI 0x0f
JXZ full_config
.BAD_COMMAND
short_config:
LDX 0xaa
CALL match
LDX 0xf3
CALL match
LDX 0x6a
CALL match
CALL eop
PLOAD 0
ANDI 192
ADDI 10
DELAY 42
JMP ack
full_config:
LDX 0x55
CALL match
LDX 0xd3
CALL match
LDX 0x68
CALL match
CALL eop
PLOAD 0
ANDI 192
ADDI 16
DELAY 40
JMP ack
set:
CALL match
LDX 0x6a
X_XOR_RX
JXZ setaddr
XORI 0x20
JXZ setcfg
.BAD_COMMAND
setaddr:
# B decodes the new address and checks the full request CRC.
DELAY 2655
TEST UIO0 LOW 1
PLOAD 0
ANDI 192
JXZ assign
.BAD_COMMAND
assign:
LDX 63
DELAY 41
JMP ack
setcfg:
LDX 0x55
CALL match
LDX 0x55
CALL match
LDX 0x55
CALL match
LDX 0x55
CALL match
LDX 0x55
CALL match
LDX 0x55
CALL match
LDX 0xed
CALL match
LDX 0x92
CALL match
CALL eop
PLOAD 0
ANDI 192
JXZ bad
LDX 159
DELAY 42
ack:
BYTE 1
CALL command
RX_X
PSTORE 0
# Single serial dispatch for all three response engines.
command:
PIN UO1 LOW 5
shift:
SEND UO1 LSB 3
LOOP 5 shift
DELAY 1
PIN UO1 HIGH 1
RET
sync_rx:
WAIT DM LOW 100
DELAY 10
LDX 0x54
JMP match
aa:
LDX 0xAA
match:
JMP sample
again:
DELAY 10
sample:
TAKE DM MSB 1
J1 j
TEST DP HIGH 24
JMP repeat
j:
TEST DP LOW 25
repeat:
LOOP 8 again
compare:
JXZ ok
X_XOR_RX
JXZ ok
.BAD_COMMAND
ok:
RET
eop:
TEST DM LOW 1
TEST DP LOW 39
TEST DM LOW 1
TEST DP LOW 39
TEST DM HIGH 1
TEST DP LOW 11
RET
.lane B
.pin DM UI5
.pin DP UIO4
# Grant the other lanes a short pulse for EP0 and a long pulse for IN EP1.
# Bit 0 of the saved state means pending. The other seven bits hold the
# seven D- samples of the new address XOR the pattern for address zero.
LDX 0x28
POLY_HI_X
LDX 0xF8
CRC_HI_X
WAIT DM LOW 64
CALL sync
LDX 0
CALL byte_rx
X_RX
XORI 0x4E
JXZ in
XORI 0x1E
JXZ out
XORI 0x22
JXZ setup
.BAD_COMMAND

out:
DELAY 2
CALL field
CALL address
JXZ bad
DELAY 1
CALL field
CALL token_end
PIN UO4 LOW 13
JMP done

in:
DELAY 4
CALL field
CALL address
JXZ interrupt
DELAY 1
CALL field
CALL token_end
PIN UO4 LOW 17
PIN UO4 HIGH 1
PLOAD 0
ANDI 1
JXZ done
# Only a valid status handshake can commit the address.
DELAY 1520
CALL sync
LDX 0xD8
CALL byte_rx
DELAY 15
CALL eop
PLOAD 0
ANDI 254
RX_X
PSTORE 0

interrupt:
CALL field
CALL token_end
PIN UO4 LOW 38
done:
PLOAD 0
RX_X
HALT

setup:
CALL field
CALL address
JXZ bad
DELAY 1
CALL field
CALL token_end
PIN UO4 LOW 17
PIN UO4 HIGH 1
PLOAD 0
JXZ request
ANDI 1
JXZ done
request:
CALL sync
LDX 0x28
CALL byte_rx
LDX 0
CALL byte_rx
X_RX
XORI 0xAA
JXZ device
JMP done
device:
LDX 0x6A
CALL byte_rx
# USB CRC16 polynomial 0x8005. Seed after the known request prefix 00 05.
LDX 0x80
POLY_HI_X
LDX 5
POLY_LO_X
LDX 0x83
CRC_HI_X
LDX 0xCD
CRC_LO_X
DELAY 1
CALL field
# wValue bit 7 must be a transition. No bit stuffing in the supported set.
X_RX
ANDI 3
JXZ bad
XORI 3
JXZ bad
X_RX
ANDI 192
JXZ bad
X_RX
ANDI 254
XORI 0xAA
JXZ bad
XORI 0xEE
JXZ bad
XORI 0x8A
JXZ bad
XORI 0x4E
JXZ bad
XORI 0xFE
JXZ bad
XORI 0x80
JXZ bad
X_RX
ANDI 254
J1 after_j
DELAY 1
after_k:
TEST DM HIGH 1
TEST DP LOW 38
CRCP 0
TEST DM LOW 1
TEST DP HIGH 38
CRCP 0
TEST DM HIGH 1
TEST DP LOW 38
CRCP 0
TEST DM LOW 1
TEST DP HIGH 36
CRCP 0
LOOP 10 after_k
JMP first_crc
after_j:
TEST DM LOW 1
TEST DP HIGH 38
CRCP 0
TEST DM HIGH 1
TEST DP LOW 38
CRCP 0
TEST DM LOW 1
TEST DP HIGH 38
CRCP 0
TEST DM HIGH 1
TEST DP LOW 36
CRCP 0
LOOP 10 after_j
JMP first_crc
trailer:
DELAY 27
first_crc:
# X keeps the candidate through all the trailing zeros and CRC bits.
J1 prev_j
TAKE DM MSB 1
J1 zero_j
TEST DP HIGH 1
JMP one
prev_j:
TAKE DM MSB 1
J1 one_j
TEST DP HIGH 2
JMP zero
one_j:
TEST DP LOW 1
one:
XORI 1
CRCP 0
XORI 1
JMP advance
zero_j:
TEST DP LOW 4
zero:
CRCP 0
DELAY 2
advance:
LOOP 16 trailer
DELAY 11
RX_X
X_CRC_LO
XORI 13
JXZ crc_lo
bad:
.BAD_COMMAND
crc_lo:
X_CRC_HI
XORI 128
JXZ crc_ok
.BAD_COMMAND
crc_ok:
CALL eop
PIN UO4 LOW 14
X_RX
XORI 0xAB
RX_X
PSTORE 0

# Match the low seven address cells. A pending address still selects zero.
address:
PLOAD 0
ANDI 1
JXZ active
LDX 0
JMP compare
active:
PLOAD 0
DELAY 1
compare:
XORI 0xAA
X_XOR_RX
ANDI 254
JXZ hit
.BAD_COMMAND
hit:
X_RX
ANDI 3
JXZ endpoint
XORI 3
endpoint:
J1 prev
TEST DM HIGH 1
JMP return
prev:
TEST DM LOW 2
return:
RET

# Receive one byte of D- levels, and fold its eight decoded bits.
field:
JMP sample
again:
DELAY 24
sample:
TAKE DM MSB 1
J1 j
TEST DP HIGH 1
JMP bit
j:
TEST DP LOW 2
bit:
X_RX
ANDI 3
JXZ same
XORI 3
JXZ same2
LDX 0
JMP step
same:
DELAY 2
same2:
LDX 1
DELAY 1
step:
CRCP 0
LOOP 8 again
RET

token_end:
X_RX
ANDI 224
XORI 160
JXZ alternating
XORI 224
JXZ endpoint_ok
.BAD_COMMAND
alternating:
DELAY 2
endpoint_ok:
X_CRC_HI
XORI 0x60
JXZ check
.BAD_COMMAND
check:
DELAY 6
eop:
TEST DM LOW 1
TEST DP LOW 39
TEST DM LOW 1
TEST DP LOW 39
TEST DM HIGH 1
TEST DP LOW 2
RET

sync:
WAIT DM LOW 8
DELAY 6
LDX 0x54
JMP fixed
byte_rx:
DELAY 12
fixed:
JMP level
more:
DELAY 21
level:
TAKE DM MSB 1
J1 high
TEST DP HIGH 13
JMP repeat
high:
TEST DP LOW 14
repeat:
LOOP 8 more
JXZ raw
X_XOR_RX
JXZ valid
.BAD_COMMAND
raw:
DELAY 1
valid:
RET
.lane C
.pin cmd UI7
WAIT cmd LOW 100
DELAY 6
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 1
X_RX
XORI 16
JXZ s1
XORI 8
JXZ s3
XORI 12
JXZ s5
XORI 24
JXZ s6
XORI 16
JXZ s7
XORI 22
JXZ s10
XORI 16
JXZ s11
XORI 27
JXZ s16
XORI 16
JXZ s17
XORI 24
JXZ s18
XORI 16
JXZ s19
XORI 30
JXZ s28
XORI 16
JXZ s29
XORI 8
JXZ s31
HALT
s1:
DELAY 39
JMP emit16
s3:
DELAY 37
JMP emit96
s5:
DELAY 35
JMP emit96
s6:
DELAY 33
JMP emit97
s7:
DELAY 31
JMP emit49
s10:
DELAY 29
JMP emit96
s11:
DELAY 27
JMP emit40
s16:
DELAY 25
JMP emit96
s17:
DELAY 23
JMP emit97
s18:
DELAY 21
JMP emit96
s19:
DELAY 19
JMP emit40
s28:
DELAY 17
JMP emit40
s29:
DELAY 15
JMP emit40
s31:
DELAY 13
JMP emit32
emit16:
PIN UO6 LOW 1
DELAY 639
PIN UIO7 LOW 80
PIN UIO7 HIGH 40
HALT
emit96:
PIN UO6 LOW 1
DELAY 3839
PIN UIO7 LOW 80
PIN UIO7 HIGH 40
HALT
emit97:
PIN UO6 LOW 1
DELAY 3879
PIN UIO7 LOW 80
PIN UIO7 HIGH 40
HALT
emit49:
PIN UO6 LOW 1
DELAY 1959
PIN UIO7 LOW 80
PIN UIO7 HIGH 40
HALT
emit40:
PIN UO6 LOW 1
DELAY 1599
PIN UIO7 LOW 80
PIN UIO7 HIGH 40
HALT
emit32:
PIN UO6 LOW 1
DELAY 1279
PIN UIO7 LOW 80
PIN UIO7 HIGH 40
HALT
.lane D
.pin cmd UI6
WAIT cmd LOW 100
DELAY 6
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 1
X_RX
XORI 16
JXZ s1
XORI 8
JXZ s3
XORI 12
JXZ s5
XORI 24
JXZ s6
XORI 16
JXZ s7
XORI 6
JXZ s11
XORI 5
JXZ s31
HALT
s1:
DELAY 36
JMP emit1
s3:
DELAY 34
JMP emit3
s5:
DELAY 32
JMP emit3
s6:
DELAY 30
JMP emit6
s7:
DELAY 28
JMP emit7
s11:
DELAY 26
JMP emit11
s31:
DELAY 24
JMP emit31
emit1:
BYTE 0x54
CALL octet
BYTE 0xD8
CALL octet
DELAY 3
HALT
emit3:
BYTE 0x54
CALL octet
BYTE 0x36
CALL octet
BYTE 0xDA
CALL octet
BYTE 0x55
CALL octet
BYTE 0x55
CALL octet
BYTE 0x2A
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xB5
CALL octet
BYTE 0xE6
CALL octet
BYTE 0x10
CALL octet
DELAY 3
HALT
emit6:
BYTE 0x54
CALL octet
BYTE 0x28
CALL octet
BYTE 0x0F
CALL octet
BYTE 0x92
CALL octet
BYTE 0xA0
CALL octet
BYTE 0x8C
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xD5
CALL octet
BYTE 0x55
CALL octet
BYTE 0x55
CALL octet
BYTE 0x2C
CALL octet
BYTE 0x34
CALL octet
DELAY 3
PIN UIO2 1 40
HALT
emit7:
BYTE 0x54
CALL octet
BYTE 0x36
CALL octet
BYTE 0xAA
CALL octet
BYTE 0x55
CALL octet
BYTE 0xFD
CALL octet
BYTE 0x05
CALL octet
DELAY 3
PIN UIO2 1 40
HALT
emit11:
BYTE 0x54
CALL octet
BYTE 0x28
CALL octet
BYTE 0x45
CALL octet
BYTE 0xAB
CALL octet
BYTE 0x9E
CALL octet
DELAY 3
HALT
emit31:
BYTE 0x54
CALL octet
BYTE 0x36
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xAA
CALL octet
DELAY 3
HALT
octet:
SEND UIO2 MSB 40
SEND UIO2 MSB 40
SEND UIO2 MSB 40
SEND UIO2 MSB 40
SEND UIO2 MSB 40
SEND UIO2 MSB 40
SEND UIO2 MSB 40
SEND UIO2 MSB 35
RET
.lane E
HALT
.lane F
.pin cmd UIO3
WAIT cmd LOW 100
DELAY 5
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 5
TAKE cmd MSB 1
X_RX
XORI 10
JXZ s10
XORI 11
JXZ s16
XORI 16
JXZ s17
XORI 24
JXZ s18
XORI 16
JXZ s19
XORI 30
JXZ s28
XORI 16
JXZ s29
HALT
s10:
DELAY 36
JMP emit10
s16:
DELAY 34
JMP emit10
s17:
DELAY 32
JMP emit17
s18:
DELAY 30
JMP emit18
s19:
DELAY 28
JMP emit19
s28:
DELAY 26
JMP emit28
s29:
DELAY 24
JMP emit29
emit10:
BYTE 0x54
CALL octet
BYTE 0x36
CALL octet
BYTE 0x4A
CALL octet
BYTE 0xD5
CALL octet
BYTE 0xBA
CALL octet
BYTE 0xAA
CALL octet
BYTE 0x55
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xAB
CALL octet
BYTE 0xF5
CALL octet
BYTE 0xC8
CALL octet
DELAY 3
HALT
emit17:
BYTE 0x54
CALL octet
BYTE 0x28
CALL octet
BYTE 0x45
CALL octet
BYTE 0xB5
CALL octet
BYTE 0x6A
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xAA
CALL octet
BYTE 0x55
CALL octet
BYTE 0xFC
CALL octet
BYTE 0x55
CALL octet
BYTE 0x70
CALL octet
BYTE 0x76
CALL octet
DELAY 3
PIN UIO5 1 40
HALT
emit18:
BYTE 0x54
CALL octet
BYTE 0x36
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xAA
CALL octet
BYTE 0x15
CALL octet
BYTE 0x95
CALL octet
BYTE 0xAB
CALL octet
BYTE 0xD5
CALL octet
BYTE 0xAA
CALL octet
BYTE 0xAA
CALL octet
BYTE 0x33
CALL octet
BYTE 0xF0
CALL octet
DELAY 3
HALT
emit19:
BYTE 0x54
CALL octet
BYTE 0x28
CALL octet
BYTE 0xCA
CALL octet
BYTE 0xA8
CALL octet
BYTE 0xBC
CALL octet
DELAY 3
HALT
emit28:
BYTE 0x54
CALL octet
BYTE 0x28
CALL octet
BYTE 0xCD
CALL octet
BYTE 0xA8
CALL octet
BYTE 0xAE
CALL octet
DELAY 3
HALT
emit29:
BYTE 0x54
CALL octet
BYTE 0x36
CALL octet
BYTE 0x62
CALL octet
BYTE 0xAB
CALL octet
BYTE 0x4C
CALL octet
DELAY 3
HALT
octet:
SEND UIO5 MSB 40
SEND UIO5 MSB 40
SEND UIO5 MSB 40
SEND UIO5 MSB 40
SEND UIO5 MSB 40
SEND UIO5 MSB 40
SEND UIO5 MSB 40
SEND UIO5 MSB 35
RET
