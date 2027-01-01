# Develop a firmware example

Start with the [USB low-speed IN token](usb.md). It sends a request, so you can predict the complete waveform from two bytes. At address 63 and endpoint 10, the final checksum bit completes a run of six ones. The sender must insert a zero before ending the packet.

From the project root, run the [instruction model](../breadth/firmware.py), export a standalone example and check that the [assembler](../tools/atlas_asm.py) reproduces its image. These commands use Python 3.10 or later and a temporary directory.

```sh
work=$(mktemp -d)
python3 -IB breadth/firmware.py breadth/cards/usb.py
python3 -IB example.py 'USB low-speed IN token' --out "$work/token"
python3 -IB tools/atlas_asm.py "$work/token/example.asm" --check "$work/token/image.bin"
```

Look for `13 model checks passed`. Open `trials.json` in the export directory. In the eighth trial the host queues `3f05`. The decoder recovers `3f0a`, the address and endpoint as separate bytes. The export also includes a listing and a complete boot stream.

## Write a case

In a working copy, use the [USB example](../breadth/cards/usb.py) as a starting point. Each Python file under `breadth/cards` exports a list called `CASES`. A case describes one program and the observations that distinguish a correct exchange from a plausible mistake.

- Give the case a unique `name`, a `family`, a reference `url` and a core `clock` in whole MHz. State what the example implements and what the external circuit must supply in `scope`.
- Put the instructions for one lane in `asm`. The runner supplies the lane declarations. On A, `OUT` maps to UO1 and `IN` to UI3. With `wide=True`, `CLK` and `AUX` map to UO2 and UO3.
- Supply at least two `trials` with different expected messages. Each trial gives the queued bytes in `tx`, the capture length in `ticks` and the decoded bytes in `expected`. Keep the queue width constant. Tick zero is the first instruction issued.
- Implement `decode(out, clk, aux)` using only the sampled wires. Pick a sample in `damage` to invert. The altered trace must produce a different answer or raise `ValueError`. For USB the decoder checks framing, timing, stuffing and the checksum.

Run `python3 -IB breadth/firmware.py breadth/cards/usb.py` with your file in place of `usb.py`. This checks the decoder against an archived model. For new programs also use the [guarded lane A predictor](pulse.md#predicting-a-different-program). The archived model can miss a wrong job width, a second CAP input or a jump that leaves and re-enters a loop. To claim a hardware simulation result, run the [RTL and functional gate checks](verification.md#run-the-simulator) and compare the captured pins.

The [original case specification](../breadth/CONTRACT.md) is preserved with the frozen design. Its old checkout path for the assembler now corresponds to `tools/atlas_asm.py` in this repository.
