# A636 · per-lane timing between jobs

The owner approved one 9-bit setting per lane, after the three-lane baseline passed. Keep the [M2 engine](003-three-lanes.md) on the core clock. A new DLYREG instruction (`C0D0`) costs one issue tick plus 0–511 extra ticks from its lane's setting. It reuses the hold timer. Immediate delays, the 65,536-tick watchdog, input pipeline and queue reservations retain their timing.

## What changes at the pins

Load the new profile **A636** instead of A626. Reassemble existing sources. Other instruction words keep their meaning. An existing program only changes its timing if it executes DLYREG. The [host protocol](../host.md) uses the same pins and 16-strobe frame. A configuration commits at a clean synchronized close when the addressed lane has no TX bytes, is idle and has no sticky fault. A close coincident with HALT is still busy. Unread RX results may remain. Every lane has nine bits and a valid bit. Reset or loss of enable clears all three.

A rejected configuration leaves the phase, cache and setting intact. A successful one toggles the global phase. Verify its tagged lane/value echo via a probe. At ten clocks per bit and 180 clocks per frame this occupies 360 clocks or 6 µs at 60 MHz. The echo confirms acceptance of a command. It does not independently test the storage flops. After an uncertain reset, stop and reconcile before retrying any external action.

## Change SPI speed without a reload

```python
from tools import isa, programs
from tools.host import Host

_, b, c = programs.banks()
image = isa.image((programs.rate_spi(), b, c), (8, 1, 1))
# First load and verify this image on the wire, then check GO.
host = Host.from_image(image)
setting = programs.spi_setting(837_000, 8)
assert setting == 26 and programs.spi_ticks(setting, 8) == 4667
write = host.configure(0, setting)
# Shift write, call receive, then probe and require "configured".
```

Use [the session example](../host.md) for the two replies and [the pin regression](../../test/reaction.py) for a working exchange. The 23-word mode 0 program keeps nine fixed clocks per half plus one DLYREG. If H = 10 + setting, SCK = 30 MHz / H at 60 MHz. First rise is at 11 + H. HALT is at 23 + (16 × bytes + 1) × H. A requested ceiling of 837 kHz therefore gives 833.333 kHz. Check the achieved rate, clock high/low times and peer requirements separately.

| Setting | H | Nominal SCK | Eight-byte job |
|---:|---:|---:|---:|
| 20 | 30 | 1 MHz | 3,893 ticks |
| 50 | 60 | 500 kHz | 7,763 ticks |
| 290 | 300 | 100 kHz | 38,723 ticks |
| 497 | 507 | 59.172 kHz | 65,426 ticks |
| 498 | 508 | 59.055 kHz | Watchdog at 65,536 |

**Two hazards.** For eight bytes, settings 498–511 miss the deadline even though some have already clocked all 64 bits. Also, DLYREG faults on first use without a valid setting. A raw PUSH can select a peer before that instruction. In the test, CS falls at 11, MOSI rises at 19, and fault 4 releases both at 20. Use the image-aware driver. It refuses a PUSH to any program containing DLYREG before a matching echo. Direct wire clients must provide their own guard.
