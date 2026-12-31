.pinmap 0
.lane A
HALT
.lane B
HALT
# Unflipped lane C, normal pin map. Launch starts with open-drain pads released.
.lane C 2
.pin SCL UIO6
.pin SDA UIO7
BYTE 0xA4
PIN SDA LOW 180          # START
address_write:
PIN SCL LOW 64
SEND SDA MSB 206
PIN SCL HIGH 96
TEST SCL HIGH 172
LOOP 8 address_write
DELAY 1                  # Final pass has no redirect refill
PIN SCL LOW 64
PIN SDA HIGH 206
PIN SCL HIGH 96
TEST SDA LOW 173         # Address ACK
PAYLOAD
pointer:
PIN SCL LOW 64
SEND SDA MSB 206
PIN SCL HIGH 96
TEST SCL HIGH 172
LOOP 8 pointer
DELAY 1
PIN SCL LOW 64
PIN SDA HIGH 206
PIN SCL HIGH 96
TEST SDA LOW 174         # Pointer ACK

PIN SCL LOW 64
PIN SDA HIGH 206
PIN SCL HIGH 179
BYTE 0xA5
PIN SDA LOW 180          # Repeated START
address_read:
PIN SCL LOW 64
SEND SDA MSB 206
PIN SCL HIGH 96
TEST SCL HIGH 172
LOOP 8 address_read
DELAY 1
PIN SCL LOW 64
PIN SDA HIGH 206
PIN SCL HIGH 96
TEST SDA LOW 173         # Read address ACK
NEXT                     # Stage the first zero result and take the placeholder
read_byte:
PIN SCL LOW 64
PIN SDA HIGH 206
PIN SCL HIGH 96
TAKE SDA MSB 172
LOOP 8 read_byte
DELAY 1
PIN SCL LOW 64
PIN SDA HIGH 206
PIN SCL HIGH 96
TEST SDA HIGH 174        # Controller NACK
PIN SCL LOW 64
PIN SDA LOW 206
PIN SCL HIGH 180
PIN SDA HIGH 180         # STOP
HALT
.lane D
HALT
.lane E
HALT
.lane F
HALT
