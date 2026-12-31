# Six edges on one clock

Imagine a UART peripheral sends a broken byte while five other ports have deadlines. Which edges can slip? This exercise gives every lane a transition on the same 90 MHz tick. Then it removes the UART response, first by damaging a stop bit and later by replacing the program. The other five lanes must keep their appointments down to the output enables.

Run `python3 -IB examples/extensions/run.py mixed` from the project root to check the saved capture. The JSON uses zero-based ticks. Look at `windows.control.resolved_360_each_side` for eight microseconds of pin activity. Start each line at its `initial` level at offset −360 and toggle on each listed offset. Offset 0 is tick **214342**.

| Lane | Task | Transition at offset 0 |
|---|---|---|
| A | SPI mode 0 target, 500 kHz | UO1 falls for the first reply bit. The preceding command byte determines that bit. |
| B | UART 8N1 responder, 500 kbaud | UIO4 begins the reply by sinking the start bit. |
| C | I²C controller, 200 kHz | UIO6 releases SCL high for the first bit of data after the address ACK. |
| D | Quadrature receiver | UO7 falls to report a direction change sampled five ticks earlier. |
| E | Manchester transmitter, 250 kbit/s | UO5 falls at the beginning of bit five of the byte. |
| F | Clause 22 MDIO controller, 1 MHz | UIO3 raises MDC for the first bit of the PHY's data. |

[The six programs](six.asm) use one cold image. The host queues the jobs serially and the peers supply timed stimuli. The deliberate offsets put the six transitions together. C writes `39` to address `52` hex. D samples phase Y at eight falling X edges and reports `A5`. E sends `43`, bit then inverse, most significant bit first. F addresses PHY 1, register 2, releases the data wire for turnaround and takes `BE EF` from the scheduled target.

## Change one thing at a time

| Tick | Trial | Required observation |
|---:|---|---|
| 214342 | Control | A takes `76` and replies `45` within the same select. B takes `69` and sends its complement `96`. |
| 237686 | Bad stop | Hold UI5 low for the 180 ticks of the stop bit. B leaves TX released. The host collects one fault 2 at tick 243305, confirms the stopped state, then clears it. |
| 261606 | One changed SPI bit | Send `56` on MOSI with unchanged firmware. A's CRC-8 becomes `A5` so MISO stays high. B replies normally again. |
| 285238 | Quiet control | Drain and pause B. Keep the host quiet during the time a replacement would take. |
| 319414 | Replace B | The five edges coincide with echo bit 24, counting from zero. Verify all 512 bytes, close ACK and image/backup state before resuming B. |
| 353878 | New program | [B](fast.asm) takes the same `69` at 1 Mbaud and replies with CRC-8 `18`. All six lines change together again. |

[The observer](observe.py) compares three bytes per tick in the order UO, UIO enable, UIO data. It masks out host DOUT throughout and excludes only the affected lane in the first two comparisons. The bad-stop and one-bit trials each compare 22,672 ticks with control. Quiet and replacement compare **all** lane outputs for 33,600 ticks, including the entire 8,226-bit transaction. A separate check requires the exact expected drive pattern across all 360,000 clocks and rejects six single-tick mutations. One removes F's high clock enable when a pull-up would conceal the error.

This is a digital exercise with scripted peers, ideal pull-ups and integer clocks. The SPI return is dedicated. Keep select low for the entire frame. The I²C target always acknowledges and never stretches the clock. The quadrature example measures direction once per cycle, and Manchester is a line code. Bench timing, asynchronous margins and general protocol compliance remain outside this test.
