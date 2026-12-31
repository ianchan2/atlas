# What counts as a reply?

A trace can look right when the host already knows every bit. Ask a different question. Which bit does the peripheral get to choose, and how would changing it show up in the reply?

All eight experiments below use the same RTL and routed netlist. Each row links to its programs, input schedule and checker. The last column gives the scope of the test.

| Experiment | Change at the pins | Boundary |
|---|---|---|
| [Six at once](experiment.md) | Break a UART stop bit or change a command in a live SPI transfer. Only the addressed lane changes its reply. | Scheduled peers and distinct pins. |
| [iBus sensor](challenge.md) | Crossing a checksum carry changes three reply bytes. A bad poll gets no drive. | One synthetic temperature sensor. |
| [CAN arbitration](../examples/extensions/arbitration/README.md) | Lose arbitration, listen to the winner and decide whether to drive ACK. | Base identifiers and a modeled dominant wire. |
| [I²C target](../examples/extensions/i2c_target/README.md) | Read the new register value after STOP. Interrupt the write and the old value survives. | One addressed byte, nominal 100 and 400 kHz. |
| [SPI target](../examples/extensions/spi_target/README.md) | Write the register in one mode and read it back in another. | Four clock modes and a dedicated return. |
| [USB interrupt OUT](../examples/extensions/usb_ls/README.md) | Flip a data bit. The bad checksum suppresses ACK. | One-byte low-speed transfer. |
| [USB control read](../examples/extensions/usb_control/README.md) | Complete the setup, data and status stages or stop on an unexpected packet. | Fixed nine-packet probe for the first eight descriptor bytes. |
| [Ethernet ARP](../examples/extensions/ethernet10/README.md) | Insert a different requester ID. The reply address and frame check sequence must follow. | Four cooperating lanes and a synchronous 10 Mbit/s digital PHY interface. |

## When losing is the right answer

Queue `A5` for CAN identifier `403`. On a quiet bus the transmitter finishes normally. Now make a second transmitter win with `402`. At the last identifier bit, Atlas tries to send a recessive one and sees a dominant zero.

It must stop transmitting. Leaving the bus alone forever would be a different bug. If the rest of the winning frame is valid, Atlas owes it one dominant ACK bit. If we corrupt its CRC, even that one bit would be a mistake.

```sh
python3 -IB examples/extensions/run.py arbitration
```

Inspect tick **220558** in this case. The winning bit has reached the sampler. Atlas next drives only at ticks **224548–224667**, the ACK slot. The fixture represents an identical shared prefix with one driver. It does not test real transceiver timing or all error states.

## A useful distinction

The USB descriptor demonstration recognizes a specific exchange. It cannot enumerate an arbitrary device. The Ethernet example computes a reply for a family of requesters. It can still miss a correctly formed frame if the peer is early. Neither experiment includes a physical transceiver.

The [eight records](../examples/extensions/README.md) contain 4,564,026 clocks in each simulation model. Use the [trace viewer](inspection.md) to inspect the waveforms or [verification guide](verification.md) to check the outputs. The [catalogue](catalogue.md) separately lists individual frames, device transactions and smaller pieces of protocols.
