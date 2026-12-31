# Set 3

These programs share the frozen pin harness and assembler with the two earlier sets. This set has its own stimulus, image numbers, receipts and saved pin data. All commands below run from the release root.

## Follow a choice through two lanes

Find **Elan complemented fields** in the [catalogue](../../docs/catalogue.md). Both trials queue `4D 96`. Compare the level of UI3 at launch and the function on UO1. The second lane observes that wire through UI5. The two bytes returned by A contain the selector and the chosen function. B returns just the function. The software decoder separately checks the complete envelope. The [timing notes](optical7.md) describe the sampled fields and omitted physical effects.

## Replay and inspect

```sh
python3 -IB collection.py verify
python3 -IB example.py 'Elan complemented fields' --out /tmp/atlas-elan
python3 -IB collection.py build /tmp/atlas-inputs
```

The first command needs only Python and the release files. It checks the frozen design and functional gate netlist, rebuilds the inputs and assembly, decodes the shared capture and compares the report, index and plots. It also flips one specified output sample per trial. A rejected mutation and a changed decoding have separate counts. The independent receiver program, when present, runs on B during the original trial. Software changes to saved samples never count as extra chip trials.

The example export always places its first lane on A. For a replay of packed images, use the listings from the third command. Each image includes reset, boot, host traffic, idle and one or more observation windows. In the report, `start` is inclusive and `stop` is exclusive, measured from the start of that image. In a plot, `offset` is the start in the same units. Each pin array gives its initial bit followed by the local sample numbers where the bit changes. UO comes from the capture and UI from the applied test stimulus. An idle UI stays visible when another trial drives that pin.

## Make a new capture

Set `KIT` to the IHP `libs.ref` directory and `BIN` to the directory containing Icarus and vvp. Use fresh output directories. The lock from the build above checks every program source, the design manifest, the stimulus, image boundaries and assembly listings before simulation.

```sh
python3 -IB simulate.py collection /tmp/atlas-set3 --kit "$KIT" --bin "$BIN" --model both --lock /tmp/atlas-inputs/lock.json
python3 -IB collection.py export /tmp/atlas-set3
```

For separate runs, select `--model rtl` and `--model gate` with different destinations, then give both directories to `collection.py export` in RTL, gate order. The exporter requires two complete captures with byte-for-byte equality and the expected receipts, inputs and decoded reports. It writes a new evidence directory if absent. If one exists, it checks the files in place.

## Audit the numbers

The [trial report](../../evidence/collection/report.json) records observations per image. Its legacy `protocols` field counts named examples. The [index](../../evidence/collection/counts.json) groups examples by source module and by each author's family label. Labels may describe a signalling method, an interface or an application. They can overlap across standards. The standalone image hash identifies assembled code and configuration. Different images can exercise the same protocol.

Each example contributes one row. A **paired** row also has an on-chip listener. A **scripted** row has an input schedule on at least one trial. An example can be both. The `different_output_same_tx` flag requires two trials with identical queued bytes, different applied levels within the common interval and different decoded output. Clock counts include each matching RTL and gate sample once. The `window_clocks` subtotal counts just the nonoverlapping observation windows, including any idle margin inside them.
