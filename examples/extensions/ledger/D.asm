# Stretch a UI6 pulse to one of two widths on open-drain UIO2.
.lane D
DELAY 48
TAKE UI6 MSB 1
J1 short
DELAY 1
PIN UIO2 LOW 160
HALT
short:
PIN UIO2 LOW 96
HALT
