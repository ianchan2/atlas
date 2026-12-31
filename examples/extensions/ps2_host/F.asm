# PS/2 host. One job per wire byte. Queue zero for RX, nonzero for TX.
# Open drain on both pads. Each timing constant assumes a 60 MHz core.
.lane F 1
.pin CLK UIO3
.pin DAT UIO5
    LDX 0x80
    POLY_HI_X
    CRC_HI_X      # width 1, x+1, seed one for odd parity
    X_PAYLOAD
    JXZ receive
    CALL odd
    TEST CLK HIGH 1
    TEST DAT HIGH 1
    PIN CLK LOW 200
    DELAY 3200
    DELAY 3200    # 110 us inhibit before asserting start
    PIN DAT LOW 200
    DELAY 400
    PIN CLK HIGH 1
    WAIT CLK HIGH 32
    TEST DAT LOW 1
    PAYLOAD
send_bit:
    WAIT CLK LOW 192
    DELAY 600
    SEND DAT LSB 1
    WAIT CLK HIGH 64
    LOOP 8 send_bit
    WAIT CLK LOW 64
    DELAY 600
    TX_X
    SEND DAT MSB 1
    WAIT CLK HIGH 64
    WAIT CLK LOW 64
    DELAY 600
    PIN DAT HIGH 1
    WAIT CLK HIGH 64
    TEST DAT HIGH 1
    WAIT CLK LOW 64
    TEST DAT LOW 1   # physical ACK at eleventh falling edge
    WAIT CLK HIGH 64
    WAIT DAT HIGH 64
    X_PAYLOAD
    RX_X
    HALT

receive:
    WAIT CLK LOW 192
    TEST DAT LOW 1
read_bit:
    WAIT CLK HIGH 64
    WAIT CLK LOW 64
    TAKE DAT LSB 1
    LOOP 8 read_bit
    X_RX
    CALL odd
    WAIT CLK HIGH 64
    WAIT CLK LOW 64
    JXZ even_bit
    TEST DAT HIGH 1
    JMP stop
even_bit:
    TEST DAT LOW 1
stop:
    WAIT CLK HIGH 64
    WAIT CLK LOW 64
    TEST DAT HIGH 1
    WAIT CLK HIGH 64
    HALT

odd:
    CRCP 0
    CRCP 1
    CRCP 2
    CRCP 3
    CRCP 4
    CRCP 5
    CRCP 6
    CRCP 7
    X_CRC_HI
    RET
