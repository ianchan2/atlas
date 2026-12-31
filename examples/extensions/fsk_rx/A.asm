# BBC Micro 1200 baud cassette, synchronized falling zero crossings on UI3.
# Accept a one-byte final block of file "A". Load and execution addresses
# are CRC-protected metadata only. Return status and strobe good payloads.
.lane A
.pin TAPE UI3

# Require 16 successive short cycles. Search any remaining carrier for
# the first long cycle (the start bit). Scan shares the octet decoder.
leader:
    WAIT TAPE LOW 8
    DELAY 15
    TEST TAPE LOW 32
    TEST TAPE HIGH 4
    LOOP 16 leader
    CALL scan
    XORI 0x54         # 2A reversed
    JXZ header
    JMP wrong_format
header:
    RESET_CODEC
    CALL octet
    XORI 0x82         # 41 reversed
    JXZ terminator
    JMP wrong_format
terminator:
    CALL octet
    JXZ addresses
    JMP wrong_format
addresses:
    CALL octet        # load address, little endian
    CALL octet
    CALL octet
    CALL octet
    CALL octet        # execution address
    CALL octet
    CALL octet
    CALL octet
    CALL octet        # block number, low
    JXZ block_hi
    JMP wrong_format
block_hi:
    CALL octet
    JXZ length_lo
    JMP wrong_format
length_lo:
    CALL octet
    XORI 0x80         # one byte
    JXZ length_hi
    JMP wrong_format
length_hi:
    CALL octet
    JXZ flags
    JMP wrong_format
flags:
    CALL octet
    XORI 1            # 80 reversed, last block
    JXZ spare0
    JMP wrong_format
spare0:
    CALL octet
    JXZ spare1
    JMP wrong_format
spare1:
    CALL octet
    JXZ spare2
    JMP wrong_format
spare2:
    CALL octet
    JXZ spare3
    JMP wrong_format
spare3:
    CALL octet
    JXZ header_crc
    JMP wrong_format
header_crc:
    CALL octet
    CALL octet
    X_CRC_HI
    JXZ hlow
    JMP bad_header
hlow:
    X_CRC_LO
    JXZ payload
    JMP bad_header
payload:
    RESET_CODEC
    CALL octet
    TX_RX             # private until both checksum bytes have passed
    CALL octet
    CALL octet
    X_CRC_HI
    JXZ dlow
    JMP bad_data
dlow:
    X_CRC_LO
    JXZ emit
    JMP bad_data
emit:
    DELAY 24
    PIN UO1 LOW 2
    PIN UO3 HIGH 2
bit_out:
    SEND UO2 LSB 3    # bit-reversed TX, so wire order here is MSB first
    PIN UO1 HIGH 4
    PIN UO1 LOW 1
    LOOP 8 bit_out
    MASK UO 7 1 2
    LDX 0
    JMP report
wrong_format:
    LDX 1
    JMP report
bad_header:
    LDX 2
    JMP report
bad_data:
    LDX 3
report:
    RX_X
    HALT

scan:
    WAIT TAPE LOW 2
    DELAY 15
    TEST TAPE LOW 32
    TAKE TAPE MSB 1
    J1 scan
    DELAY 28
    JMP start_tail
octet:
    WAIT TAPE LOW 2
    DELAY 15
    TEST TAPE LOW 32
    TEST TAPE LOW 32
start_tail:
    TEST TAPE HIGH 32
    TEST TAPE HIGH 1

# Resynchronize on each negative crossing at the cell boundary.
# Four quarter-cell center samples at +16/+48/+80/+112.
# The second sample distinguishes 0011 from 0101, the third checks it.
bit_in:
    WAIT TAPE LOW 2
    DELAY 15
    TEST TAPE LOW 32
    TAKE TAPE MSB 1
    J1 mark
    DELAY 30
    TEST TAPE HIGH 30
    JMP quarter4
mark:
    DELAY 29
    TEST TAPE LOW 32
quarter4:
    TEST TAPE HIGH 1
    LOOP 8 bit_in

# Perform CRC work inside the stop bit. LSB-first input shifted left,
# so X bit zero holds original bit seven.
    WAIT TAPE LOW 2
    DELAY 15
    TEST TAPE LOW 32
    TEST TAPE HIGH 32
    TEST TAPE LOW 18
    X_RX
    CRC16 0
    CRC16 1
    CRC16 2
    CRC16 3
    CRC16 4
    CRC16 5
    CRC16 6
    CRC16 7
    DELAY 5
    TEST TAPE HIGH 1
    RET
