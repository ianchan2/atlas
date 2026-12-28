# Interface review before M1

> Historical M0 proposal. See [the M2 decision](003-three-lanes.md) for the implemented design.

**Draft for the owner.** These assignments are a concrete proposal for estimating pin cost. The checked-in [pinout](../../info.yaml) is the adder. The programmer contract can still change.

| Proposed connection | Direction and purpose |
|---|---|
| ui[0], ui[1], ui[2] | Host strobe, serial data in, active-low frame select. Synchronize into the core domain. Never use an external strobe as a generated core clock. |
| uo[0] | Serial status and readback. Keep at a defined idle level during reset. |
| ui[4:3], uo[3:1], uio[3:0] | Lane A gets two dedicated inputs, three outputs and four bidirectional pins. |
| ui[7:5], uo[7:4], uio[7:4] | Lane B gets three dedicated inputs, four outputs and four bidirectional pins. |

Start with fixed ownership. Example concurrency uses A for SPI controller (clock, data out, select and data in) and B for UART RX/TX. Either lane could use two bidirectional pads with external pull-ups for I²C. Treat open drain as a selectable hardware drive rule. A high value means release. Test that output data is never high while enabled in that mode.

## Loader and state timing to review

```text
 power-up / reset -> SAFE -> LOAD -> CHECK -> READY -> RUN
                       ^       |       |        |       |
                       +-------+-------+--------+-------+
                        abort, timeout, fault or halt

 core edge        n       n+1       n+2       n+3       n+4
 input event      after n
 sync stage 1               1
 sync stage 2                         1
 private WAIT                                    sees 1
 next DRIVE                                                commits
```

1. Reset invalidates the image. No dependence on initial instruction bits. Remain quiescent until an entire bounded image, length and entry point validate. Require an explicit start after readback. Disallow writes while running. Review exactly how a stop, failed load or missing strobe releases ownership. The host must reload after power loss.
2. Budget a 1 Mbit/s synchronous serial link initially. Hold data stable around the sampled strobe and require a defined setup and hold interval in core cycles. Specify framing, byte order, bounds, readback mismatches, watchdog, reset priority and when output enables can change before coding. Separate instruction reload from run-time data movement. Demonstrate bounded autonomous bursts first and measure FIFO needs before promising streaming.
3. The timing sketch assumes an already waiting private lane and a pin transition just after edge n. A second scheduling slot may add latency. Review metastability assumptions, clocks lost on stalls, taken-branch cost, timeout behavior, start-bit phase and first SPI bit preload. For outputs, use a registered path and a documented reset policy for every pin.
4. Proposed instruction effects to cost are masked drive/release, wait for level with timeout, timed delay, shift/sample and counted branch. Determine how branch targets, timeouts and pin masks fit 16 bits by working three listings, including IO setup and completion. Do not allocate opcodes until those listings fit.

## Hand-check gate

The next package should show bit fields and one decoded instruction, a cycle table for reset → interrupted load → reload → first output, example listings with word counts and pin edges, and the same peer traces for both candidates. Reject if any base program needs mid-byte host actions, any wait can deadlock the host, two lanes can own one pad, or the proposed example cannot fit. Present conflicts and the smallest revision for human review before implementing engine RTL.
