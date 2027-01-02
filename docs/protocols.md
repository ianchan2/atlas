# Protocol experiments

## Try a new device

[Watch two lanes learn an I²C reply](../test/shadow/README.md) from the bus itself. The program has room for eight addresses. [Change a sixth service](../test/round/README.md) eight times while five others answer without host intervention. Compare those tests with the [330 firmware examples](catalogue.md) for wire formats, transaction roles and limits.

## Change one program while the system is running

In [the stepper register experiment](../test/bridge/README.md), a driver writes a byte, a different wire format changes it, and the same driver reads and modifies the result after rollback. The controller runs a fixed sequence of host commands. A–E choose their bit periods from the wire. Try [the UART register subset](../test/interop/README.md) alone, or [an I²C to HDQ swap](../test/continuity/README.md) with a client that derives its next request from the previous reply.

To edit an example, start with [a lane in the browser](../Atlas.html#bench). For six lanes, use [the timing compiler](../test/pace/README.md). The [changing-format challenge](../test/draw/README.md) adds memory, a check byte, different line codes and a specified turnaround. The [logic-analyzer examples](../test/recordings/README.md) use measured input intervals.

## Explore the earlier experiments

Start with [the protocol switch](../examples/extensions/switch/README.md). The same pad carries UART, then Joybus ID, then UART again during a single boot. In the [pin viewer](../Atlas.html#signals), compare **After a bad tag**, **One wire, two owners** and **Back to UART**. Watch when B drives the pad and when it releases it.

Run `python3 -IB examples/extensions/run.py --help` for the complete list. For example, `python3 -IB examples/extensions/run.py live_memory` checks the repeated START read from the repository root. The root inventory `SHA256SUMS` covers all the programs. The historical extension inventories cover the first eight and the next two separately.

The experiments below use the same RTL and routed netlist. Each row links to its programs, input schedule and checker. The last column gives the scope of the test.

| Experiment | Change at the pins | Boundary |
|---|---|---|
| [Change protocols](../examples/extensions/switch/README.md) | Damage a replacement, try the original UART, install a Joybus ID responder and roll back to UART without rebooting. | Same pad, fixed map and scripted peers. ID only. |
| [USB enumeration](../examples/extensions/usb_enum/README.md) | Assign either of two addresses, read the descriptors, configure and recover an interrupt report after losing its ACK. Reject a change to any one address bit. | Scheduled low-speed digital peer, fixed request subset and reports. |
| [Curtain Call](../examples/extensions/curtain/README.md) | Withhold permission from a sign. Cut a reply mid-byte, fill the queue and damage a cue. Only complete accepted cues reach the sign. | Two-entry queue and one cue in flight. The 64-clock guard excludes the initiating grant at +10. |
| [Retry ledger](../examples/extensions/ledger/README.md) | Discard the first reply. Retry more slowly, then corrupt the checksum. Two neighboring services keep their own timing. | Custom digital exercise with 1–4 payload bytes. |
| [Ethernet clock recovery](../examples/extensions/ether_sync/README.md) | Reverse drift halfway through a request. Recover the frame and return the right address. Flip one FCS bit to suppress the reply. | Sliced Manchester with carrier, serial data out, restricted ARP. |
| [USB endpoint zero](../examples/extensions/usb_ep0/README.md) | Omit the first status ACK and damage the second. Only the third attempt gets a valid ACK and changes the address. | Fixed requests, addresses 0 and 5, ideal low-speed digital pair. |
| [FSI tag relay](../examples/extensions/fsi/README.md) | Change the four-bit tag. Both edges of the clock carry reply data. | Established link, ping only. |
| [Competing deadlines](../examples/extensions/stress/README.md) | Move an I²C edge one tick. The same byte can commit or time out while a UART shares the deadline. | Seeded schedule, ideal pull-ups. |
| [Six at once](experiment.md) | Break a UART stop bit or change a command in a live SPI transfer. Only the addressed lane changes its reply. | Scheduled peers and distinct pins. |
| [iBus sensor](challenge.md) | Crossing a checksum carry changes three reply bytes. A bad poll gets no drive. | One synthetic temperature sensor. |
| [PS/2 keyboard](../examples/extensions/ps2_host/README.md) | Send Identify and distinguish the physical ACK from the keyboard’s reply. Reject bad framing or parity and request a resend. | One command or reply byte per job. The host sequences retries. |
| [Cassette receiver](../examples/extensions/fsk_rx/README.md) | Recover a file from digital crossings. A valid header and a damaged data CRC leave the output quiet. | A one-byte BBC Micro block. Compressed timing and a sliced digital input. |
| [CAN arbitration](../examples/extensions/arbitration/README.md) | Lose arbitration, listen to the winner and decide whether to drive ACK. | Base identifiers and a modeled dominant wire. |
| [Replace B during a read](../examples/extensions/live_memory/README.md) | Compare a repeated START read after a failed write, with and without a simultaneous 512-byte replacement. | F stores a volatile page. A, C, D and E run pulse trains. |
| [Service and recovery](../examples/extensions/recovery/README.md) | Force D to stop while linked, then try to detach, clear or discard. With no link, discard and clear can restore service. | The linked case needs a cold restart. |
| [I²C page memory](../examples/extensions/eeprom/README.md) | Write past the end of a page and read across the wrap with a repeated START. Delay STOP after ACK and the previous page survives. | One volatile two-byte page, controller supplies all clocks. |
| [USB lost ACK](../examples/extensions/usb_retry/README.md) | Repeat a valid DATA packet. A responds again without delivering the data twice. Corrupt it and the wire stays quiet. | One low-speed OUT byte, fixed endpoint, two host slots per success. |
| [I²C target](../examples/extensions/i2c_target/README.md) | Read the new register value after STOP. Interrupt the write and the old value survives. | One addressed byte, nominal 100 and 400 kHz. |
| [SPI target](../examples/extensions/spi_target/README.md) | Write the register in one mode and read it back in another. | Four clock modes and a dedicated return. |
| [USB interrupt OUT](../examples/extensions/usb_ls/README.md) | Flip a data bit. The bad checksum suppresses ACK. | One-byte low-speed transfer. |
| [USB control read](../examples/extensions/usb_control/README.md) | Complete the setup, data and status stages or stop on an unexpected packet. | Fixed nine-packet probe for the first eight descriptor bytes. |
| [Ethernet ARP](../examples/extensions/ethernet10/README.md) | Insert a different requester ID. The reply address and frame check sequence must follow. | Four cooperating lanes and a synchronous 10 Mbit/s digital PHY interface. |

## Losing arbitration on CAN

Queue `A5` for CAN identifier `403`. On a quiet bus the transmitter finishes normally. Now introduce a second transmitter with identifier `402`. On the last identifier bit, Atlas sends a recessive one but reads a dominant zero. It has lost arbitration.

Atlas must stop transmitting and receive the rest of the winning frame. If the frame is valid, Atlas must drive one dominant ACK bit. Corrupt the CRC and that bit must disappear.

```sh
python3 -IB examples/extensions/run.py arbitration
```

Inspect tick **220558** in this case. The winning bit has reached the sampler. Atlas next drives only at ticks **224548–224667**, the ACK slot. The original fixture gives one driver the common prefix. With [routed delays](../timed/README.md#bus-turnaround), its exclusive-drive check fails at two earlier identifier positions. A second fixture lets both transmitters sink shared zeros from the start. Atlas releases before each loss sample and acknowledges only valid winners. Neither fixture tests transceiver timing or all error states.

## Which clock matters?

Choose **Identify** in [the pin viewer](../Atlas.html#signals). In this capture, the PS/2 host drives both wires, then lets the keyboard supply the clocks. There are two acknowledgements. The first is a bit on the wires at the end of the command. The second is the byte `FA`. The keyboard ID should then be `AB 83`. Three attempts at the last byte have bad parity, a bad start and a bad stop. The host requests a resend each time. The [pin log](../examples/extensions/ps2_host/capture/decision.txt) shows when it finally accepts `83`.

The cassette receiver has no separate clock wire. A zero takes one long cycle and a one takes two short cycles. The core samples a bit in four places. In **Good block**, zoom in on the marker to read `96`. Only count rising clocks while UO3 is high. The line also rises as the outputs return to idle at the end of the byte. In **Damaged byte**, the CRC check fails and none of the eight output clocks appears.

At 128 core ticks per bit, real-time 1,200 baud would need a 153.6 kHz clock for this program. The simulation compresses both the input and the program in time. It tests their ratios. The [boundary cases](../examples/extensions/fsk_rx/capture/decision.txt) include an edge delayed by 16 ticks that passes and one delayed by 17 that fails on this input.

## When a fixed sampler loses the frame

Compare rows 7 and 8 in the [Ethernet pin log](../examples/extensions/ether_sync/capture/decision.txt). Both inputs last 5,184 clocks and carry the same address. Their midpoints move in opposite directions by about three bits before the rates reverse. Even choosing the best of nine fixed phases and either polarity gives 247 and 251 wrong bits. B follows transitions. E restores byte order. C and D check and build the restricted ARP reply. A transmits. F keeps pulsing through both requests.

The [USB status retry](../examples/extensions/usb_ep0/capture/decision.txt) tests a different decision. The host repeats one poll. When the address change is pending, the device sends an empty DATA1 packet three times. A missing ACK and then a damaged ACK leave the old address in service. A valid ACK commits the change. The same SETUP to address zero now gets silence. The [delayed replay](../timed/README.md#bus-turnaround) also checks the driver enable between samples. This covers a subset of enumeration and uses fixed line patterns. Neither receiver includes a physical transceiver.

## Programming trial records

These are elapsed times for the automated programming sessions described in [Development and review](method.md#protocol-trials). They cover implementation and prediction. Task selection, integration, simulation and review are outside the timed interval.

| Task | Test vectors during programming | Program | Session time |
|---|---|---:|---:|
| [iBus sensor](challenge.md) | Withheld | 111 words | 133 s active |
| [FSI relay](../examples/extensions/fsi/README.md) | Supplied in order | 47 words | 89 s |
| [Retry ledger](../examples/extensions/ledger/README.md) | Supplied in order | 103 words | 109 s |
| [Curtain Call](../examples/extensions/curtain/README.md) | Withheld | A 37 words, B 17 words | Not measured |
| [MAX31855](../test/max31855/README.md) | Withheld | A 26 words | Not measured |
| [Delta strobe](../test/delta/README.md) | Withheld | F 29 words | 74 s |

The [iBus log](../examples/extensions/ibus/effort.md) records 287 seconds including a 154-second pause. The [trial chronology](../examples/extensions/ibus/README.md) uses local timestamps. The [FSI log](../examples/extensions/fsi/answer/effort.md) records the assembly and prediction steps. These times measure the automated sessions only.

[Inspect the waves](inspection.md) · [Verify the results](verification.md) · [Smaller protocol examples](catalogue.md)
