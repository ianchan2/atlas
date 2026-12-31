# Three jobs for a serial port

The same six-lane chip can answer a request, remember a write or start a transaction. These examples come with the programs, stimulus generator and recordings. From the root of the project, run `python3 -IB check_io.py`. It uses Python's standard library.

## Can six replies begin at once?

Give each lane a UART connection. Set A to 115,200 baud and F to 250,000. Put the other four at different rates between them. Start six requests at different times so the replies fall due together. A single scheduler would have six deadlines to meet on one clock.

![Requests in brown, replies in green](six.svg)

The first falling edge of every reply lands on clock 206,687. The figure shows a 200 µs window centered on that edge. Both directions use the same wire.

Each lane takes a byte, combines it with a mask and returns a CRC-8. The [programs](../examples/uart/boot.asm) use 55 words each. The host also receives the six original bytes. The lines are half duplex, idle high, with a pull-up on each.

| Lane | Baud | Peer offset | In | Out |
|---|---:|---:|---|---|
| A | 115,200 | −1.50% | 00 | 99 |
| B | 128,000 | −0.87% | FF | DA |
| C | 153,600 | −0.14% | A5 | 8C |
| D | 192,000 | +0.35% | 5A | CF |
| E | 230,400 | +0.99% | 81 | 0D |
| F | 250,000 | +1.50% | 7E | 27 |

The [checker](../examples/uart/case.py) locates the start bits and samples the replies. One more request to F has a low stop bit. F reports fault 2 and stays quiet. The offsets above are individual tests. They do not establish a general tolerance.

## Which write counts?

[Lane A](../examples/spi/A.asm) acts as an SPI register. Keep the host idle after arming it. Write a value with command `02`. Read it back with `03 00`. Then cut a write short after 12 bits. The next read must still return the previous value.

The [test](../examples/spi/case.py) uses mode 0 at 2.5 MHz and checks six reads. They return `00 A6 A6 39 39 D3`. The repeats show that the truncated write and an invalid command both left the register alone. Use a dedicated return wire. MISO parks high between transactions.

## Who lets go of SDA?

[Lane C](../examples/i2c/C.asm) reads a register at I²C address `52` hex. It writes the pointer `39`, generates a repeated START and reads one byte. The target acknowledges the three preceding bytes and sends `5A`. C sends a NACK and a STOP.

A trace of SDA alone can miss a bug. If both sides pull low on the same clock, SDA still reads low. The [checker](../examples/i2c/case.py) also follows the output enables. It sees the START, repeated START and STOP at samples 197,293, 207,643 and 217,993. This exercise uses an ideal pull-up and a scheduled target. Clock stretching, arbitration and analog timing are separate questions.

## What runs at 60 MHz?

A second SPI program puts Atlas on the other side of the link. A [controller on A](../examples/spi_modes/boot.asm) handles all four combinations of clock polarity and phase. The host selects a page for each mode. It sends two full-duplex bytes per mode at 2.5 MHz. The [checker](../examples/spi_modes/case.py) reads data in both directions and rejects a changed bit in mode 3.

The [two-rate I²C program](../examples/i2c_rates/C.asm) also changes speed by switching pages. A [second observer](../examples/i2c_rates/case.py) measures the high and low parts of each clock, checks the bytes and confirms the bus is released.

| Page | Low / high in clocks | Data rate | Pointer | Returned byte |
|---|---|---|---|---|
| 0 | 306 / 294 | 100 kHz | 39 | 5A |
| 1 | 90 / 60 | 400 kHz | B1 | A6 |

Try `python3 -IB check_io.py spi_modes` and `python3 -IB check_io.py i2c_rates`. These nominal bit rates assume an ideal timebase and immediate line release. Measure the actual bus before using the programs on a board.

## Reproduce one result

```sh
python3 -IB check_io.py spi
python3 -IB check_io.py spi --kit "$KIT"
```

The first command rebuilds the input schedule and decodes the saved capture. The second uses the [simulator](verification.md) to produce fresh RTL and functional gate traces, checks both against the [recorded hashes](../evidence/io.json) and decodes the result. The UART, SPI target and first I²C exercises use a 90 MHz core. The other two use 60 MHz.
