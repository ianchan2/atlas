.pinmap 0
.lane A 3
# Three caliper bytes, packed here with the earliest bit in bit 7.
WAIT UI3 LOW 16
byte:
CAP UI3 HIGH UI4 EDGE 16
LOOP 8 byte
JLAST done
NEXT
JMP byte
done:
HALT

.lane B 5
# Align to the last low part of the request. Skip response low and high.
WAIT UI5 LOW 16
WAIT UI5 HIGH 16
WAIT UI5 LOW 16
WAIT UI5 HIGH 16
WAIT UI5 LOW 16
bit:
WAIT UI5 HIGH 16
DELAY 44
TAKE UI5 MSB 1
WAIT UI5 LOW 16
LOOP 8 bit
JLAST done
NEXT
JMP bit
done:
HALT

.lane C
HALT
.lane D
HALT
.lane E
HALT
.lane F
HALT
