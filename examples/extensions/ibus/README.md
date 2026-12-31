# One new sensor after freeze

An independent selector chose FlySky iBus SENS, a half-duplex telemetry link. The sensor responds on the same wire to discovery, type and measurement. The host supplies a sample before the receiver asks its question. It never supplies the command or the reply. A single 111-word program parses all polls, decides whether to answer and calculates both check bytes. The selector's [task and public references](task.md) specify the exercised subset.

## Independence and cost

| UTC on 31 Dec 2026 | Record |
|---|---|
| 07:45:15 | Atlas 6AD8 source, netlist, assembler, loader and manual frozen at commit 2e2ed01b07036b7ecd09a5cddeb319ee74e146c7. |
| 07:47:44 | Fresh selector sealed the first choice, [15 inputs](inputs.json), timing and criteria before programming. See [search limits](selection.md) and [hashes](selection.sha256). |
| 07:47:57 | A separate fresh programmer received the task and a [kit](KIT.sha256) restricted to five programming chapters, tools and the pin scheduler. The test vectors, checker, hardware and model were withheld. |
| 07:52:44 | Programmer sealed [A.asm](A.asm), [predictions](predictions.md), [listing](listing.txt) and [effort](effort.md). One source attempt and one successful compilation. 133 active wall seconds, plus an unrelated 154-second pause. |
| 07:53:42 | Evaluator recorded the [expected edge lists](expected.json) and [manifest](forecast.sha256) before starting the wrapper on the same second. |

These roles were separate AI contexts, with instructions and separate working directories on one machine. The elapsed times describe this exercise only. The records are local logs with hashes, without third-party timestamping. The programmer had no trial feedback before sealing. No reselection, firmware change or new instruction was needed. The full image contains 3,078 bytes including empty space. Lane A uses 111 of 256 words, one bidirectional pad, one input and one result, one return slot, one loop and the codec register as scratch. B uses 28 words for the concurrent peer test. The same image is loaded once for all 30 jobs on A.

## What the pins show

* At 60 MHz, the receiver drives UIO0 through an ideal pull-up at nominal 115,200 bit/s, 8N1. The test varies request start and bit interval. The target synchronizes to each byte. It checks framing, size, operation, address and both check bytes before taking the wire. For samples 86 and 87, replies change from 06 A1 56 02 00 FF to 06 A1 57 02 FF FE in hex. The low check byte wraps and the high byte changes.
* Fifteen trials run alone, then with a UI5-triggered B transmitter sending 26 UART frames per poll on UO4 at 250 kbit/s. The checker tests every B bit cell, every A enable and release, all other data outputs and the host receipts. Compare [decoded cases](capture/decision.txt) with the [raw edge annotations](observer.json). Seven polls get responses per pass. Eight get no drive, including bad checks, truncated data and bad stop bits. A returns zero on semantic refusal, fault 2 on low stop, fault 1 on timeout. The host drains and clears errors only between trials.
* A reply begins 5,948–6,048 ticks after the request ends. The largest edge displacement from the ideal response grid is 4⅔ ticks. The interpreter predicts each actual transition, including instruction overhead. No A output edge moved between passes. Internal terminal ticks are model predictions. The capture confirms external timing and later job results.
* This is one addressed, host-armed sensor with a synthetic temperature source. It excludes radio, servo commands, analog pull-up timing, retries and multi-sensor arbitration. It does not establish that no one has ever considered the protocol. The novelty screen covered recorded work and the frozen catalogue.

## Reproduce from the root

```sh
python3 -IB examples/extensions/ibus/history.py
python3 -IB examples/extensions/ibus/prediction_check.py
python3 -IB examples/extensions/run.py ibus
python3 -IB examples/extensions/ibus/observe.py
```

The first command checks the original seals and regenerates the listing, stimulus, image and forecast. The second checks every handwritten timing prediction against a binary interpreter and adds 1,536 model-only measurements across the sample range and three rates at two launch offsets. The remaining commands check the actual capture and report annotations. [Fresh simulation](../README.md) runs identical stimulus against RTL and the gate netlist. The packet decoder uses independent arithmetic and tests three deliberate trace mutations. The interpreter implements just the exercised instruction subset, with a local synchronized pin model. It neither models the whole chip nor generates the packet expectations.
