# An iBus temperature sensor

A FlySky iBus receiver polls a temperature sensor, then releases the wire. The sensor has to recognize its address, check the request and take over that same wire in time to reply.

The hardware, assembler, guide and earlier examples were frozen before [iBus was chosen](../examples/extensions/ibus/selection.md). In this [programming trial](method.md#protocol-trials), the program and its timing predictions were recorded before the test vectors were revealed.

## Two temperatures, one carry

The host supplies a sample and the receiver chooses what to ask for. Here it sends the same measurement request twice, at different start times and rates. Both replies use 115,200 bit/s. Increasing the sample from 86 to 87 changes three bytes of the reply.

```diff
-06 A1 56 02 00 FF
+06 A1 57 02 FF FE
```

The first four bytes sum to `00FF` in the first reply and `0100` in the second. Subtracting each sum from `FFFF` gives `FF00` and `FEFF`. The sensor transmits the low byte first, so the last two bytes change from `00 FF` to `FF FE`.

In [the pin viewer](../Atlas.html#signals), compare **Temperature sample** with **Checksum carry**. Watch the external drive, the output enable and the resulting level on the wire. Now compare **Temperature sample** with **Bad checksum**. The sample, launch time and bit rate stay fixed. Changing the poll from `04 A1 5A FF` to `04 A1 5B FF` flips one bit. Atlas leaves the wire released for the entire request and response window.

## Does a second lane change the response time?

The [program](../examples/extensions/ibus/A.asm) uses 111 words on lane A and one bidirectional pad. The test replays the same 15 polls twice, first with A alone and then with B sending 390 UART frames. In each pass A replied seven times and ignored eight polls. At 60 MHz, the replies began 5,948 to 6,048 clocks after the request ended. Every transition on A occurred at the same offset in both passes.

```sh
python3 -IB examples/extensions/ibus/history.py
python3 -IB examples/extensions/ibus/prediction_check.py
python3 -IB examples/extensions/run.py ibus
python3 -IB examples/extensions/ibus/observe.py
```

The first two checks reconstruct the inputs and test predictions. The last two check the saved simulation, including the drive and release times. Compare the [predictions](../examples/extensions/ibus/predictions.md) with the [decoded replies](../examples/extensions/ibus/capture/decision.txt).

The experiment covers one addressed, host-armed sensor, with synthetic input and ideal pull-up timing. It leaves multiple sensors on the wire, radio operation and real line timing untested.

## A second test with both clock edges

The [FSI relay](../examples/extensions/fsi/README.md) forwards a four-bit tag using both clock edges. Changing a tag bit produces another valid ping with a different reply. A flipped bit in a fixed field suppresses the reply. The first outgoing edge still occurs 18 clocks after the last input edge, whether B is idle or sending UART data.
