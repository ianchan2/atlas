# Relaying a four-bit FSI tag

The relay reads a tag on both edges of the incoming clock. For a valid ping, the first outgoing clock edge must follow the final input edge within 64 clocks. A malformed or truncated ping must leave both outputs idle.

The [task](SPEC.md) and [ordered vectors](vectors.json) were fixed at 18:39:26 UTC on 31 December 2026, after revision `8a028519`. The [programming kit](KIT.sha256) included those files, the programming guide, assembler, host tools and fixture. The RTL, gate traces, other examples and checker were withheld. See the [trial records](../../../docs/protocols.md#programming-trial-records) for the timing and scope of the exercise.

The [47-word program](answer/A.asm) and [predictions](answer/expected.json) were fixed before wrapper simulation. The first assembly and prediction run both succeeded. To check the model, observer and saved trace, run these commands from the project root.

```sh
python3 -IB examples/extensions/fsi/case.py model
python3 -IB examples/extensions/fsi/test_observer.py
python3 -IB examples/extensions/run.py fsi
```

The simulation covers 235,088 clocks at 60 MHz with a single boot. Lane A starts one tick after the host accepts a zero byte. An external source drives each 1,200-clock window with the host idle. A separate observer decodes both directions and checks every output transition, idle interval and timing margin.

The first pass runs A alone. The second repeats the same 12 requests while B sends two UART frames per request at 1.2 Mbaud. A’s data, clocks and output enables match the first pass on every tick.

The RTL and functional gate simulations both passed on the first replay. In each pass, seven tags were relayed with exactly 18 clocks of latency. Four malformed inputs returned `FF` locally and one truncated input timed out. All five left the reply pins idle.

The 576 additional cases exercise only the instruction model. See the [pin assignments and limits](SPEC.md) and the [original predictions and timing record](answer/effort.md).
