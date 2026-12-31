# Use the same pad for a different protocol

B starts as a 500 kbaud UART responder. It takes a request on UI5 and sinks or releases UIO4 for the reply. A replacement makes **UIO4 itself** a bidirectional GameCube Joybus ID line. Rollback returns B to UART service. The chip boots once at 90 MHz. Its pin map, lane counts, other five programs and original [boot source](../mixed/six.asm) do not change.

## Replay

Run the following commands from the project root. The first checks the paired digital capture. The next two challenge the wire and host checkers. The fourth uses an instruction model. A [separate observer](../../../test/switch_raw.py) reads the raw capture without using the main decoder or its host transaction log. It regenerates inputs, recovers the two tags and echoes from the serial pins, counts peer transitions and checks all B pulse widths.

```sh
python3 -IB examples/extensions/run.py switch
python3 -IB examples/extensions/switch/sensitivity.py
python3 -IB examples/extensions/switch/test_decode_b.py
python3 -IB examples/extensions/switch/word_model.py
python3 -IB test/switch_raw.py
```

For fresh simulations, set `KIT` to the matching IHP `libs.ref`, then run `python3 -IB examples/extensions/run.py switch --kit "$KIT" --model both --out /tmp/atlas-switch` with a fresh destination. The run includes reset, loading, serial diagnostics and peer traffic.

## Follow the ownership change

The host pauses a drained B before changing code. A live load sends 512 program bytes, their complements and a 16-bit tag. It checks each echoed byte and the close acknowledgement. Even a perfect echo cannot establish acceptance.

| Operation | Quiet start | Active start | Decision tick | Required result |
|---|---:|---:|---:|---|
| Flip the last tag bit | 225412 | 259588 | 292505 | All 512 bytes echo. ACK stays low. Diagnostic 001. UART still answers. |
| Use the correct tag | 321684 | 355860 | 388777 | ACK high. Diagnostic 031 shows the new bank and backup. |
| Roll back B | 473220 | 507396 | 523958 | The old code is active again with diagnostic 001. |

Each comparison covers 32,928 clocks. The [checker](case.py) compares all 23 output, enable and data bits except host UO0. Inputs may differ only on host UI0–2. A quiet window has no host frames. For rollback, a short management command falls inside the window, with its ACK on the same tick as the other five lanes' edges.

- A receives SPI command `76` and replies with CRC-8 `45` within select. C sends `39` over I²C to address `52`, with two external acknowledgements.
- D observes eight quadrature directions, E sends Manchester `43` and F reads `BE EF` from a Clause 22 MDIO peer. E has no incoming peer. The [earlier decoder](../mixed/observe.py) checks all five wire formats.
- The reject pair advances the SPI peer 17 clocks and delays quadrature 37 clocks. The install pair delays SPI 31 and advances quadrature 23. These offsets apply identically inside each pair. The raw isolation comparison has no realignment. Only the format decoder shifts those two groups back to reuse the original timing model.

Across the three pairs, 98,784 quiet clocks match their busy counterparts. In each active window the output groups for A, C, D, E and F change on 6, 52, 6, 14 and 140 ticks respectively. Only rollback has all five changing on a single clock. During both image transfers, the changes are spread out.

A [two-copy RTL proof](../../../test/isolation/README.md) checks unlinked B against the other five lanes across arbitrary numbers of cycles. Separate runs from identical cold prefixes suppress one frame at a time. The proof needs matching peer inputs and memories, an inactive A/B listener and a restricted set of received commands.

## What B actually handles

For the UART request `69`, B returns `96` before the attempted change, after refusal and after rollback. With the [31-word replacement](joy.asm), a console sends `00` and a stop bit. B answers `09 00` followed by a queued status byte, either `23` or `03`, then a stop bit. A wrong request `01` must produce no drive and one fault 2. The host drains the fault, checks the diagnostic and clears it before continuing.

The [wire observer](decode_b.py) checks every command and response cell, idle intervals and driver ownership. Following [Jeff Longo’s measured timing and ID fields](https://jefflongo.dev/posts/gc-controller-reverse-engineering-part-1/), this digital fixture uses 450-clock console cells and 360-clock device cells, MSB first. Low durations for zero and one are 338 and 112 clocks from the console, 270 and 90 from B. The console widths round the half-tick values. B samples only three points per command cell. A pulse change between those samples can escape the program even when the external observer would detect it.

The console and UART peer are scripted and never contend. The fixture assumes an ideal pull-up and one job per request. Only ID is implemented. The two status bytes are host inputs, with no simulated origin or polling state machine. Rollback restores code, leaving private bytes and prior external effects alone. This capture uses functional digital models without delays. A [separate routed replay](../../../timed/README.md) uses the same stimulus and checks the timing of every visible transition. Both omit board I/O.
