## How it works

This bring-up revision exercises the Tiny Tapeout interface. It adds the unsigned bytes A on ui and B on uio. The low eight bits of the sum appear on uo. Bit zero is the least significant bit of each byte. Bidirectional pins are inputs at all times. The adder is combinational and ignores clock and reset. Programmable operation is still under review.

## How to test

Select the design. Apply 20 and 30 and check for 50. Apply 255 and 1 and check for zero. Run the repository tests for comparisons against the behavioral model.

## External hardware

A digital input source and a way to observe the eight dedicated outputs suffice. No external clock is required for this revision.
