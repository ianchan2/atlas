# Trading update time for host service

**This experiment is outside the layout.** The [shipped link](../../src/link.v) sends an entire replacement in one transfer. The [alternative](candidate.v.in) splits it into 64 chunks to let the host collect results from other lanes. The experiment substitutes one source in a temporary simulation and leaves the normal build alone.

While the host replaces F, A through E receive simultaneous falling edges every 1,601 clocks. Each executes a nine-clock strobe and returns the capture timestamp. Repeat at offsets 0, 300, 817 and 1,600. Compare equal 77,920-clock workloads, including service after a short transfer. The first two schedules illustrate the trade.

| Host schedule | Transfer clocks | Results received | Longest edge to pulse | Longest edge to POP ACK |
|---|---:|---:|---:|---:|
| Shipped link, then immediate reads | 32,928 | 900 of 975 | 20,592 | 33,397 |
| One chunk then five reads | 77,920 | 975 of 975 | 7 | 1,292 |
| Reads scheduled for a known phase | 66,880–67,360 | 975 of 975 | 7 | 1,567 |
| Two chunks then five reads | 62,560 | 975 of 975 | 17 | 12,822 |

Only the four offsets above were simulated. Scheduling for a known phase needs the arrival time in advance. With two chunks per sweep even a correct byte can arrive several periods late. At 901 clocks between events, one chunk per sweep delivered 404 of 435 at offset 300.

The alternative adds 11 flip-flops. Identical synthesis scripts estimate a 12.089% increase in link cell area and a 0.730% increase in wrapper cell area excluding SRAM. For a burst on one lane the [firmware solution](../../test/spill/README.md) instead trades a spare lane for buffering. It keeps the shorter update. Neither solution can preserve arbitrary traffic.

## Protocol used in the experiment

Pause and drain an eligible lane without a backup. Address 7 EXT OP2, data E0 plus lane number, starts a 178-bit window. Follow with a 16-bit 5A00 plus chunk number, eight bytes, their complement and the original live tag over the entire prefix. Check the echo starting at bit 98 and the ACK. Only accepted zero-payload peer POPs preserve progress. Bad closes and other commands abandon progress. Ordinary commands retain their effects. There is no timeout while CS stays high.

After 64 chunks, address 7 EXT OP3, data F0 plus lane number, publishes the image. Check image and backup. The bench schedules commands in advance and checks receipts afterward. A live client must stop on any failed check.

## Reproduce

To check the archived RTL traces offline, run `python3 -IB experiments/loader/replay.py . --read experiments/loader/records`. The clocks are separate from matched RTL and gate samples.

For fresh results from the project root, use the [pinned IHP SRAM models](../../examples/extensions/README.md#fresh-simulations), Icarus Verilog and Yosys. Export KIT pointing to libs.ref. The last command also needs the matching typical Liberty files.

```sh
export KIT
python3 -IB experiments/loader/replay.py .
python3 -IB experiments/loader/prove.py
python3 -IB experiments/loader/area.py .
```

The [bench](replay.py) tests all 178 truncations of chunk 1 and 18 commit truncations, corruption, timeout, interruption, backup, four F pages and rollback. Both versions reproduce the original 438,868-clock recovery trace, including its three losses. The [link induction](prove.py) starts from clear and covers counts, progress, CRC state continuity, address and backup exclusion, abandonment and publication. It omits CRC arithmetic, the rest of the wrapper, SRAM contents, liveness and timing. The [estimate](area.py) uses typical 1.2 V synthesis. This alternative has no routed implementation or gate qualification.
