# Writing a first program

Suppose a camera needs a 100 ns trigger. At 90 MHz that's nine clocks. We'd also like a way to tell which trigger we just sent, so we'll give each trigger a one-byte label and read it back.

## A five-word program

Save this as `pulse.asm` in the project root. The first lane makes the pulse. We need a complete image for boot, so give each of the other five lanes a single instruction.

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

Run this in the same directory. The [instruction model](../breadth/firmware.py) starts sampling at the first instruction. It checks the returned label against `rx`.

```sh
python3 -IB - <<'PY'
import sys
from pathlib import Path
sys.path[:0] = ["tools", "breadth"]
import atlas_asm, atlas_host as host, firmware

image = atlas_asm.assemble(Path("pulse.asm").read_text())
boot = host.boot_stream(image)
job = dict(tx=b"\xaa", rx=b"\xaa", ticks=16)
_, pulse, _ = firmware.predict(dict(wide=True), job, image)
print("UO2", "".join(map(str, pulse)))
print("Boot bytes and tag", len(boot), boot[-2:].hex())
PY
```

```text
UO2 1111111110000000
Boot bytes and tag 6158 0218
```

This is a digital prediction. The script sends nothing to a device.

## Trigger it

For a host with a [serial transport](host.md#clocking-one-window), [cold boot](host.md#cold-boot) with `boot` in one window. Require an exact echo and ACK. Send `04155` hex as an 18-bit word to push label `AA` into A. After completion send `02001` to pop the result. Check [both grants and ACKs](host.md#first-exchange). Expect `AA`. This confirms the job finished. Only a pin measurement can confirm the external pulse width.

## Change one thing

Change `HIGH 9` to `HIGH 10` and run the assembler again.

```text
A page 0 finish at 15 misses deadline 14
```

The assembler caught a one-clock slip before boot. Change `.deadline 14` to `.deadline 15` to accept the longer job, then predict the pulse again. This directive sets a compile-time check. The [programmable hardware deadline](host.md#setting-a-deadline) is set separately. The fixed watchdog trips at tick 65,536.
