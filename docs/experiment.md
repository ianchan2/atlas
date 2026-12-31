# Six at once

We can count how many protocols fit on a chip. A harder question is whether six of them can need the same clock.

The host starts six jobs in sequence. We choose when the peers send their inputs so that the jobs will each change one pin at tick **214342**. This is a deliberately arranged collision of deadlines. The six pins are distinct.

![Pin transitions in three trials](simultaneous.svg)

| Lane | Job | At the center of the first window |
|---|---|---|
| A | SPI target | The CRC of command `76` is `45`. MISO falls for its first bit. |
| B | UART responder | The reply to `69` is `96`. Its start bit pulls the wire low. |
| C | I²C controller | SCL rises after the address acknowledgement. |
| D | Quadrature receiver | The direction output falls five clocks after sampling the other phase. |
| E | Manchester transmitter | The fifth bit of `43` begins. |
| F | MDIO controller | MDC rises to sample the first bit of the PHY’s answer. |

All byte values are hexadecimal. In [the pin viewer](../Atlas.html#signals), choose **Six edges** and step back one clock. Each row changes. No host instruction runs between those six edges.

## Take one away

Hold B’s input low for its stop bit. B stops. The host reads fault 2 at tick 243305 and clears B before the next job. The other five lanes match the control for all **22,672 clocks** of the comparison, including output enables. Checking enables matters. A pull-up can make a released pin look exactly like a driven one.

Now restore B and change the SPI command from `76` to `56`. Its CRC becomes `A5`. MISO is high already, so this time A loses an edge. The five unaffected lanes again match for 22,672 clocks. This distinguishes a response to new data from a recording of the control waveform.

## Replace a program

Drain B, pause it and run the other five jobs twice. The first time the host stays quiet. The second time it replaces B’s program. B is paused in both runs. At tick **319414** in the update run, the five transitions coincide with bit 24 of the memory echo, counting from zero. We compare 33,600 clocks, including the whole transfer, excluding only the host’s own serial output. All six lanes agree with the quiet run.

After restart, the [new B program](../examples/extensions/mixed/fast.asm) takes the same byte at twice the rate. It returns `18`, a CRC, instead of the complement. Six transitions line up again at tick **353878**.

## A clock we got wrong

In the first version, F waited one clock too long after the MDIO preamble. The checker found 444 mismatches, all on F. Removing the extra wait fixed the program. The comparison stayed the same.

```sh
python3 -IB examples/extensions/run.py mixed
```

The [six programs](../examples/extensions/mixed/six.asm) use scripted digital peers, a dedicated SPI return and ideal pull-ups. The I²C target acknowledges without stretching. The [observer](../examples/extensions/mixed/observe.py) checks all 360,000 clocks and rejects six single-clock mutations. See [how to view the traces](inspection.md).
