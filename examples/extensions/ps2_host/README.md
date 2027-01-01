# PS/2 keyboard host

Run the stored pin replay from the repository root.

    python3 -IB examples/extensions/run.py ps2_host

For a fresh RTL and functional gate replay use the same command with
`--model both --out "/tmp/atlas-ps2_host" --kit "$KIT"` and Icarus on PATH.
See [the extension runner](../README.md#fresh-simulations).

## Exchange

[Lane F](F.asm) uses 68 words, UIO3 for clock and UIO5 for data with
open-drain outputs and external pull-ups. The core runs at 60 MHz. Each
nonzero queued byte requests a transmission. Zero requests one incoming
byte. This convention reserves zero on transmit. A command and each reply
use separate bounded jobs so the exchange can exceed a single 65,535-tick
watchdog. No reload is needed.

* The host inhibits clock for 110 µs, asserts data low, and releases clock
  10 µs later. The keyboard supplies every following clock in both directions.
  The host sends eight bits least significant first, generates odd parity
  with a one-bit polynomial, releases data for stop and tests the device's
  physical low ACK on pulse 11. Only then can it return the transmitted byte.
* The scripted peer clocks all 11 pulses for an initial Echo (`EE`) but
  leaves the physical ACK high. No Echo response byte follows. After
  fault recovery, Identify (`F2`) receives physical ACK and the distinct
  command reply `FA`, then keyboard ID byte `AB`. Three attempts at the
  final byte `83` have bad parity, start and stop respectively. Each is
  followed by a host Resend (`FE`) with its own physical ACK. The final
  `83` is valid.
* The lane checks framing and parity before publishing a received byte.
  Each malformed transfer must instead return TEST fault 2. The serial
  controller drains that fault, clears the stopped lane with service 9
  and schedules the next job. Resend policy and ID interpretation belong
  to the controller. The scripted recovery sequence assumes a synchronized
  peer and an idle bus. A missing ACK alone cannot prove the keyboard
  ignored a command.

[The checker](case.py) reconstructs the two wires from device pulls and
recorded chip output enables. It samples host bits on rising edges and
device bits on falling edges, checks ownership, timing, parity, physical
ACK, fault records and successful bytes, and challenges the decoder with
11 additional trace mutations. The [decision log](capture/decision.txt)
lists zero-based edge ticks. The fixture spans 775,916 core clocks
including cold boot. Clock periods vary between frames from 3,740 to
3,890 ticks (15.42–16.04 kHz).

This is a scheduled digital peer. Its input trace is fixed before replay,
and each side's wire behavior is checked afterward. The example covers
a single keyboard ID and bounded turnaround times. It excludes unsolicited
scan codes, arbitrary response delays, analog rise time, level translation,
contact noise and metastability. Use appropriate interface electronics for
a real keyboard.

Timing and command references are Adam Chapweske's
[PS/2 Mouse/Keyboard Protocol](https://www.burtonsys.com/ps2_chapweske.htm),
the Gdańsk University of Technology [keyboard reference](https://www.ue.eti.pg.gda.pl/fpgalab/info_kbd/info_kbd_en.html)
and the [OSDev PS/2 keyboard command table](https://wiki.osdev.org/PS2_Keyboard).
