# A register with a changing wire format

Write a Python function `lane_source(i, p)` in `language.py` returning assembly starting with `.lane A 1` for i = 0, through F for i = 5. The caller assembles all six programs with the default pin map, then runs one boot and repeated concurrent rounds. The host sends one zero per lane per round and reads exactly one byte back. No other configuration. Programs must fit a lane. Each independent peer owns a request line. The response wire is separate, idle high, and open drain with a pull-up on F. Use pins in this order.

| Lane | Read | Reply |
|---|---|---|
| A | UI3 | UO1 |
| B | UI5 | UO4 |
| C | UI7 | UO6 |
| D | UI6 | UO7 |
| E | UIO1 | UO5 |
| F | UIO3 | UIO5 |

A profile p is a dictionary with the string keys and integer values below. All times are integer 60 MHz clocks at the package, before input synchronizers. Intervals exclude their right endpoint.

| Key | Domain |
|---|---|
| T | 32, 40, 48, 56, 64, 72, 80, 88 or 96 |
| S | 24, 32, 40, 48, 56 or 64 |
| check | any byte |
| salt | any byte |
| input | 0, 1 or 2 |
| output | 0 or 1 |
| lsb_in | 0 or 1 |
| lsb_out | 0 or 1 |
| gap | 0 through 63 |

## Read

The request idles high. Its first falling edge t is 32 through 2,048 clocks after the lane's own PUSH acknowledgement. One low cell and one high cell precede two bytes, a value x and a check byte c, without an intervening gap. All cells last T clocks. Data starts at t + 2T. For both bytes, transmit bit 0 first if lsb_in and bit 7 first otherwise. Input 0 holds the bit for the whole cell. Input 1 holds low for T/4 for a one or 3T/4 for a zero and high for the rest. Input 2 holds the complement for the first half and the bit for the second half. Internal data edges may move up to two ticks either way. The request returns high at t + 18T. All inputs respect framing. Validation concerns the check byte only.

## Remember and answer

Each lane starts with last = 0. If c differs from (x XOR check), stay silent, leave last untouched and return last to the host. Otherwise reply with y = x XOR last XOR salt. Set last = x and return x to the host. The value persists between rounds. Resend even when x repeats.

The reply must start at t + 20T + gap, low for S clocks. Then send eight cells of S clocks each, in order selected by lsb_out. Output 0 holds each bit for the entire cell. Output 1 pulls low for S/4 for a one or 3S/4 for a zero, with high for the rest. Return high immediately after the last cell. Finish within another 16 ticks. No other pins may move. No result may be late, missing or duplicated.

The spec describes a synthetic family. Profiles are different parameter combinations inside this grammar.
