"""Lane A SPI target. All other banks parked. HALT commits the listener X byte."""
hi,lo=0x5303,0x5203          # WAIT local input 1 with a bounded timeout
zero,one=0x4600,0x4700       # TEST UIO0 (local selector 3)
take=0x3600                  # shift MOSI into RX, MSB first
program=[
    hi,zero,lo,0x8500,       # 00..03 first six command bits must be zero
    hi,one,lo,               # 04..06 seventh bit must be one
    hi,take,lo,0xb011,       # 07..10 branch on final bit, 02 writes and 03 reads
    hi,take,lo,0x870b,       # 11..14 eight MOSI bits
    0xc012,0x0000,           # 15..16 X=RX, HALT
    0xc011,                  # 17 TX=X
    0x2000,hi,lo,0x8712,     # 18..21 dedicated pin 0 sends eight MSB-first bits
    0x0000,                  # 22 HALT, park high
]
def image():
    banks=[program]+[[0]]*5
    return bytes.fromhex('6e6411111100')+b''.join(x.to_bytes(2,'big') for bank in banks for x in bank+[65535]*(64-len(bank)))
