# FlySky iBus temperature sensor

The host supplies a temperature sample before the receiver sends a poll. It supplies neither the command nor the reply. A single 111-word program handles discovery, sensor type and measurement on one half-duplex wire. It checks each request, decides whether to answer and calculates both checksum bytes. See the [task specification](task.md) for the supported subset and protocol references.

## What was known before simulation

The [programming trial](../../../docs/method.md#protocol-trials) separated task selection, implementation and evaluation into three sessions with separate working directories on one machine. The timestamps come from local logs. The hashes identify the files but do not independently establish their dates.

| UTC on 31 Dec 2026 | Record |
|---|---|
| 07:45:15 | Atlas 6AD8 source, netlist, assembler, loader and manual frozen at commit `2e2ed01b07036b7ecd09a5cddeb319ee74e146c7`. |
| 07:47:44 | The first task selected was retained. The [15 inputs](inputs.json), timing and acceptance criteria were fixed. See the [selection record](selection.md) and [hashes](selection.sha256). |
| 07:47:57 | Implementation began with the task and a [kit](KIT.sha256) containing five programming chapters, tools and the pin scheduler. The test vectors, checker, RTL and model were withheld. |
| 07:52:44 | The [program](A.asm), [predictions](predictions.md), [listing](listing.txt) and [session log](effort.md) were sealed before any test feedback. The first assembly succeeded. |
| 07:53:42 | The evaluator saved the [expected edges](expected.json) and [manifest](forecast.sha256), then started the simulation within the same second. |

The first program ran unchanged. The complete image occupies 3,078 bytes including unused space. Lane A uses 111 of 256 words, one bidirectional pad, one input and one result, one return slot, one loop and the codec register for temporary storage. Lane B uses 28 words for the concurrent test. One load covers all 30 jobs on A.

## What the pins show

* At 60 MHz, the receiver drives UIO0 through an ideal pull-up at nominal 115,200 bit/s, 8N1. The test varies request start and bit interval. The target synchronizes to each byte. It checks framing, size, operation, address and both check bytes before taking the wire. For samples 86 and 87, replies change from 06 A1 56 02 00 FF to 06 A1 57 02 FF FE in hex. The low check byte wraps and the high byte changes.
* Fifteen trials run alone, then with a UI5-triggered B transmitter sending 26 UART frames per poll on UO4 at 250 kbit/s. The checker tests every B bit cell, every A enable and release, all other data outputs and the host receipts. Compare [decoded cases](capture/decision.txt) with the [raw edge annotations](observer.json). Seven polls get responses per pass. Eight get no drive, including bad checks, truncated data and bad stop bits. A returns zero on semantic refusal, fault 2 on low stop, fault 1 on timeout. The host drains and clears errors only between trials.
* A reply begins 5,948–6,048 ticks after the request ends. The largest edge displacement from the ideal response grid is 4⅔ ticks. The interpreter predicts each actual transition, including instruction overhead. No A output edge moved between passes. Internal terminal ticks are model predictions. The capture confirms external timing and later job results.
* This is one addressed, host-armed sensor with a synthetic temperature source. It excludes radio, servo commands, analog pull-up timing, retries and multi-sensor arbitration. The search for prior implementations covered the recorded work and the frozen catalogue.

## Reproduce from the root

```sh
python3 -IB examples/extensions/ibus/history.py
python3 -IB examples/extensions/ibus/prediction_check.py
python3 -IB examples/extensions/run.py ibus
python3 -IB examples/extensions/ibus/observe.py
```

The first command checks the original seals and regenerates the listing, stimulus, image and forecast. The second checks each recorded timing prediction against a binary interpreter and adds 1,536 model-only measurements across the sample range and three rates at two launch offsets. The remaining commands check the actual capture and report annotations. [Fresh simulation](../README.md) runs identical stimulus against RTL and the gate netlist. The packet decoder uses independent arithmetic and tests three deliberate trace mutations. The interpreter implements just the exercised instruction subset, with a local synchronized pin model. It neither models the whole chip nor generates the packet expectations.
