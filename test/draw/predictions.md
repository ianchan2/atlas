# Predicted register timing

Times are package clocks in the documented digital model. Assume default pins, a pull-up on UIO5, one payload per job and the reset deadline setting.

- A–D see the falling edge at `t + 2`, E–F at `t + 3`. The same latency applies to every sample. The 4,096-tick wait covers the latest permitted edge.
- Data cell `j` is sampled at package time `t + (2 + j)T + phase` for `j = 0…15`. The phase is half a cell for input 0 or 1 and three quarters for input 2. The nearest relevant boundary is at least eight ticks away before jitter and six after it.
- Let `R = t + 20T + gap`. From the last sample through the valid path, TAKE uses one tick, the check and taken branch use four, and reply preparation uses seven. The delay fills the balance, with a minimum of 57 ticks.
- A bad check returns the previous byte at `R − 6` without writing a pin or private byte. A good check starts low at `R`. Each pulse cell writes low, the bit, then high for one, two and one quarter-cell intervals. F enables its driver only during low intervals.
- At `R + 9S` the line is high. One tick later the terminal stores and returns x. The longest program uses 64 words or fewer.

These predictions follow from the ISA and pin timing. No assembly or simulation results are assumed.
