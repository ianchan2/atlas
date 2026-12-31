# Design and verification

Can I work out the timing of a UART reply without reading the SPI program running beside it?

That question shaped my design for Atlas. In the [first prototype](history.md#three-lanes-then-six), I gave each of the three lanes its own sequencer and instruction store. Three banks of 64 instructions at 16 bits each took 3,072 flip-flops. In return, all three lanes could issue an instruction on the same clock.

For the next revision, I chose a nine-bit delay setting per lane. All three lanes still ran on one clock. If a program used the delay instruction, the host could change its bit rate between jobs without reloading it.

## Testing the design

When the design grew to six lanes, the programs moved to private SRAMs. I wanted the host to be able to replace one program without delaying a fetch on another lane.

In [the replacement experiment](inspect.html), the host rewrites F while C waits for an input. The input rises at clock 16,459 of the transfer. C pulls its output low at 16,462. Repeat the experiment with the host idle and the output falls at exactly the same clock.

A program that always pulled the pin low at 16,462 would pass both runs. The more revealing test was to delay the input by 21 clocks. The output moved by exactly 21 clocks. The [verification notes](verification.md#a-comparison-then-a-counterexample) show how the other four lanes responded.

## Implementation and review

I led the development of Atlas from the initial architecture through physical implementation. I made the architectural decisions, reviewed the simulation results myself and did much of the physical design by hand.

The first routed design missed setup by 151 ps on one path and failed hold on thirteen inputs. The two problems called for opposite changes. The late path needed less delay, while the inputs needed more. The [repair](physical.md#a-route-that-missed-timing) added 19 cells and left 34,476 existing placements unchanged. After routing and extraction, the worst setup and hold margins at 90 MHz were 240 ps and 34 ps respectively.

When comparing designs, I first worked out how to tell them apart at the pins. I used Codex to implement alternatives in RTL and firmware, then checked the simulation traces against what I expected to see. I also used it to develop the toolchain, write physical design scripts, tests and formal checks, and help analyze and document the results.

I kept implementation and verification separate wherever possible. One way to check a passing test is to give it a result you know is wrong. The USB test still passed after [flipping a leading zero](verification.md#after-the-hardware-freeze) in a saved host reply. The checker read only the last 15 bits of the 18-bit frame. It now checks all three prefix bits as well.

## Protocol trials

I used separate AI sessions to choose each task and write the firmware. The implementation session had the specification, programming guide and tools. It had no access to the RTL, checker or simulation results. The program and its predictions were fixed before the first simulation.

The [iBus sensor](challenge.md) had to handle polls withheld during programming. The [FSI relay](../examples/extensions/fsi/README.md) had a different constraint. The requests were known in advance, but changing the four-bit tag had to change the reply without moving its first clock edge. See the [trial records](protocols.md#programming-trial-records) for the inputs and session times.

## Reproduction

Python generates the inputs and checks the captures. Icarus Verilog runs the RTL and functional gate simulations. See [verification](verification.md#run-the-simulator) for the commands, [physical design](physical.md) for the layout and timing tools, and [design history](history.md#reading-the-history) for the provenance of each revision.
