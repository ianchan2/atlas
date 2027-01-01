# Writing a first program

Suppose a camera needs a 100 ns trigger. At 90 MHz that's nine clocks. We'd also like a way to tell which trigger we just sent, so we'll give each trigger a one-byte label and read it back.

## A five-word program

Use Python 3.10 or later. Work in a separate copy of the project so the [release inventory](verification.md#after-the-hardware-freeze) stays intact. Save this as `pulse.asm` at the root of that copy. Lane A makes the pulse. The other lanes each need one instruction for a complete image.

```asm
.lane A
.deadline 14
PIN UO2 HIGH 9
PIN UO2 LOW 1
X_PAYLOAD
RX_X
HALT
.lane B
HALT
.lane C
HALT
.lane D
HALT
.lane E
HALT
.lane F
HALT
```

Run `python3 -IB tools/atlas_asm.py pulse.asm`. Look for this line.

```text
A page 0 (5/256 bank words) 14 ticks
```

Why fourteen? Count from [job launch](lanes.md#job-timing). The first instruction raises UO2 at tick 2. The next lowers it at 11. Ticks 12 and 13 copy the label into X and then the result register. HALT publishes the result at 14.

## Predict the waveform

Run this in the same directory. The [guarded predictor](../breadth/first_program.py) starts sampling at the first instruction. The job supplies label `AA` in `tx` and expects the same byte in `rx`. With `wide=True` the three traces are UO1, UO2 and UO3.

```sh
python3 -IB - <<'PY'
import sys
from pathlib import Path
sys.path[:0] = ["tools", "breadth"]
import atlas_asm, atlas_host as host, first_program

image = atlas_asm.assemble(Path("pulse.asm").read_text())
boot = host.boot_stream(image)
job = dict(tx=b"\xaa", rx=b"\xaa", ticks=16)
_, pulse, _ = first_program.predict(dict(wide=True), job, image)
print("UO2", "".join(map(str, pulse)))
print("Boot bytes and tag", len(boot), boot[-2:].hex())
PY
```

```text
UO2 1111111110000000
Boot bytes and tag 6158 0218
```

Count the nine ones. Sample 0 is tick 2 after launch. The last samples show the idle pin. Try changing **both** label bytes to `\xa5`. The waveform and boot tag stay the same because the label arrives at run time. Change just `rx` and the model reports a result mismatch.

The model predicts one job on lane A with a single input, UI3. The host, queues and physical timing are outside this check.

## Change one thing

Change `HIGH 9` to `HIGH 10` and run the assembler again. It exits with code 2.

```text
A page 0 finish at 15 misses deadline 14
```

Change `.deadline 14` to `.deadline 15` and repeat the assembly and prediction. The job now finishes at tick 15. The pulse gains one high sample and the program has a new boot tag.

```text
UO2 1111111111000000
Boot bytes and tag 6158 23f7
```

The directive checks timing at assembly only. The separate [hardware deadline](host.md#setting-a-deadline) starts disabled and accepts 8 through 1016 ticks in steps of eight. Neither 14 nor 15 is selectable. The first setting that allows either job is 16. The fixed watchdog trips at tick 65,536.

## Save a boot stream (optional)

The prediction leaves no files behind. To save the **current** version of `pulse.asm`, run this from the project root. Choose a new filename for each version. The helper refuses to overwrite a file and reads it back to check every byte.

```sh
python3 -IB - <<'PY'
import sys
from pathlib import Path
sys.path[:0] = ["tools", "breadth"]
import atlas_asm, first_program

image = atlas_asm.assemble(Path("pulse.asm").read_text())
boot = first_program.save_boot(image, "pulse.boot")
print("Image bytes", len(image))
print("Verified pulse.boot", len(boot), boot[-2:].hex())
PY
```

The [assembler image](lanes.md#assembly) is 3,078 bytes. The 6,158 bytes in `pulse.boot` contain that image, its bitwise complement and a two-byte tag. Check for `0218` with nine clocks high or `23f7` with ten. Everything so far runs offline.

## Load the edited program into RTL

With Python 3.10 or later and Icarus Verilog (`iverilog` and `vvp` on PATH), run the ten-clock version from the project root. This [pin test](../examples/pin_lab.py) uses the wrapper RTL and [synchronous memory models](../examples/lab_memory.sv). It needs no PDK. For the original program use `--pulse 9`.

```sh
work=$(mktemp -d "${TMPDIR:-/tmp}/atlas.XXXXXX")
python3 -IB examples/pin_lab.py pulse.asm "$work/pulse" --pulse 10
```

You can pass the saved `pulse.boot` in place of `pulse.asm`. The [host](../fixture.py) clocks the [boot stream](host.md#cold-boot) into the simulated chip on UI0–2. It checks all 3,078 echoed bytes on UO0 and the separate ACK at tick 197097. This bench idles for 16 clocks after reset, four more than the [counter example](host.md#first-exchange).

The host pushes `AA`. Expect the PUSH grant at 197193, UO2 high from tick 197196 through 197205 inclusive and a POP returning `AA`. The test checks every sample against the expected width. Running the same ten-clock program with `--pulse 9` in a new output directory should fail at tick 197205.

Next, [change the bit order and rate of an SPI controller](peripherals.md#edit-an-spi-controller).

## Trigger it (optional)

A separate [serial transport](host.md#clocking-one-window) must clock the pins. For [cold boot](host.md#cold-boot), send the entire file MSB first in one window. Check the original image echoed during the complement and the separate close ACK with `host.boot_receipt(image, wire, ack)`. Here `wire` holds all 6,158 bytes sampled from DOUT. Reset on failure.

After a verified boot, send the 18-bit word `04155` hex to push `AA` into A. Check the ACK and write grant. Once the result is ready, send `02001` to pop it. Check the ACK, read grant, error flag and returned byte. Only a pin measurement confirms the external pulse width.

Try decoding **constructed replies** offline. Assume TX room, a successful PUSH, then a phase-one POP with a valid `AA` and no fault. The [counter example](host.md#first-exchange) sends the same commands but returns `01` in reply `4C02`. Here the POP reply is `6D54`.

```sh
python3 -IB - <<'PY'
import sys
sys.path.insert(0, "tools")
import atlas_host as host

session = host.Session()
push = host.transaction("A", tx=0xAA)
pop = host.transaction("A", pop=True)
assert (push.pack(), pop.pack()) == (0x04155, 0x02001)
sent = session.receive(push, 0x2800, 1)
assert sent.accepted and sent.tx_granted
got = session.receive(pop, 0x6D54, 1)
assert got.accepted and got.rx_granted and not got.error
assert got.byte == 0xAA
print(f"Returned label {got.byte:02X}")
PY
```

Use the actual reply and ACK for each live request. A trusted ACK can advance the phase even when an early POP has no grant. Follow the [session rules](host.md#reading-a-frame) before requesting another POP. Never replay an uncertain transfer.

## Predicting a different program

Use `first_program.predict` for new programs. It checks the entire A bank, including unused pages. The [edge capture example](lanes.md#capture-a-bit-and-its-arrival-time) assembles correctly but samples UI4 on a UI3 edge. The predictor refuses it because the result depends on a second input. It accepts `CAP UI3 HIGH UI3 EDGE 16`, where the trigger and the sample use the same pin.

The model requires a full job. A two-byte lane needs two queued bytes before it can start. The guarded predictor also refuses a loop that could exit by a jump and re-enter the same LOOP word. The original catalogue model can retain an old count there. Hardware cancels the loop on exit. In the [regression](../test/test_first_program.py), restarting a three-pass loop produces `03` and a pulse at samples 21 and 22. The earlier model predicted `02` and a pulse four clocks early. Run `python3 -IB test/test_first_program.py --rtl` with Icarus to check the actual pins and returned byte. The static guard considers both paths of a conditional and may refuse an unreachable path.

The [earlier tutorial](first-program.md) remains part of the [programming kit](../examples/extensions/ibus/KIT.sha256) used for the protocol trials. Its [original model](../breadth/firmware.py) uses the trigger level as the sampled bit for `CAP`. For a complete example with its own decoder, see [Develop a firmware example](examples.md).
