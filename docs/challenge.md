# A new protocol

Suppose the chip is already in the lab. A receiver polls a temperature sensor on a single wire. Can we impersonate that sensor by loading a program?

We froze the hardware, assembler, programming guide and earlier examples before selecting an iBus telemetry task. A separate AI programmer received a limited kit. It made a prediction before seeing the simulation. The [selection record](../examples/extensions/ibus/selection.md) describes the novelty check. This tests the kit with fresh context. It is not an independent human evaluation.

## Two temperatures, one carry

On a good poll the receiver lets go of the line. The sensor replies at 115,200 bit/s. The host supplies a sample. The peer chooses which question to ask. Here it asks for the measurement twice, using the same poll bytes at different start times and rates. The host increments the decimal sample from 86 to 87. Three bytes of the reply change.

```diff
-06 A1 56 02 00 FF
+06 A1 57 02 FF FE
```

Add the first four bytes of the first reply. The sum is `00FF` in hexadecimal. Subtract from `FFFF` to get `FF00`. The low byte goes first. With the next sample the sum increases by one. The sum crosses the byte boundary, and the two check bytes become `FF FE` on the wire.

In [the pin viewer](../Atlas.html#signals), compare **Temperature sample** and **Checksum carry**. Watch the external drive, Atlas’s output enable and the resulting wire separately. For a closer control, compare **Temperature sample** with **Bad checksum**. The sample, launch time and bit rate stay fixed. Change the poll from `04 A1 5A FF` to `04 A1 5B FF`. This one altered bit makes Atlas leave the wire entirely to the peer.

## Does the answer move under load?

Lane A uses [111 words](../examples/extensions/ibus/A.asm) and one bidirectional pad. Fifteen polls run first in isolation, then while B sends 390 UART frames. Each pass has seven replies and eight refusals. The replies start between 5,948 and 6,048 clocks after the request ends at 60 MHz. No A edge moves between passes.

```sh
python3 -IB examples/extensions/ibus/history.py
python3 -IB examples/extensions/ibus/prediction_check.py
python3 -IB examples/extensions/run.py ibus
python3 -IB examples/extensions/ibus/observe.py
```

The first two checks reconstruct the inputs and test predictions. The last two check the saved simulation, including the drive and release times. Compare the [predictions](../examples/extensions/ibus/predictions.md) with the [decoded replies](../examples/extensions/ibus/capture/decision.txt).

The experiment covers one addressed, host-armed sensor, with synthetic input and ideal pull-up timing. It leaves multiple sensors on the wire, radio operation and real line timing untested.

## Try a second frozen task

The [FSI relay](../examples/extensions/fsi/README.md) came later, after the next software freeze. A new programmer had to forward a four-bit tag using both clock edges and stay quiet on damaged framing. Try changing only the tag. The reply changes while the first outgoing edge stays 18 clocks after the last input edge, both alone and while B sends UART data.
