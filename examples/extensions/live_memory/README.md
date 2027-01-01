# Read the page while B changes programs

Can a host replace one lane without moving the ACK on another lane by even one clock? This example repeats the same external I²C read twice. The first time B is paused and the host is quiet. The second time the host transfers a new program to B. Four other lanes pulse throughout the read.

Run from the project root with the [extension runner](../README.md#fresh-simulations). A fresh RTL run uses the kit described there.

    python3 -IB examples/extensions/run.py live_memory --model rtl --kit "$KIT" --out "/tmp/atlas-live_memory"

For a separate review, use `python3 -IB examples/extensions/live_memory/case.py check /tmp/atlas-live_memory/input /tmp/atlas-live_memory/rtl/out.hex`. The full schedule takes **293,882 clocks** at 60 MHz, including one cold boot.

## What to look for

1. **Commit.** The external controller sends `A4 01 36 AD` at nominal 400 kHz. The two-byte page wraps at pointer 1, leaving `AD 36` in address order. B transmits `53` on UIO4 in response to host byte `53`.
2. **Fail after five ACKs.** The controller sends `A4 01 9C 47 01`, then holds SDA low for 1,500 clocks after SCL rises for STOP. Publishing this write would leave `47 01`. The host drains four successes and a timeout record, checks F diagnostic `405`, issues [services 10 and 9](../../../docs/host.md#services-and-faults) and requires `005`.
3. **Read twice.** At nominal 100 kHz each transfer must decode as `S A4 00 Sr A5 AD 36 P`. F acknowledges the three header bytes, then the controller ACKs `AD` and NACKs `36`. B stays paused in both trials. A, C, D and E each run sixteen open-drain pulses on UIO0, UIO6, UIO2 and UIO1 respectively. Each train begins during setup, with 1,040 clocks low and 1,040 released per period.
4. **Use the replacement.** The host checks all 512 echo bytes, the close ACK and B diagnostic `031` (new image and backup) before resuming B. The same host byte now produces `AC` both on UIO4 and in the result queue. A final 400 kHz read from pointer 1 returns `36 AD`.

All ticks below are zero-based. The two 32,928-clock windows begin at 216191 and 250847.

| Tick in the second trial | Event |
|---:|---|
| 250857 | First sample of the 8,226-bit replacement |
| 251327 | START |
| 263051 | Repeated START |
| 267313 | First echo bit |
| 268760–279578 | Both data bytes and their ninth bits, ending at the falling edge after NACK |
| 280184 | STOP |
| 283764 | Host samples the close ACK |

## How the check works

[The case](case.py) assembles the unchanged [F program](../eeprom/F.asm) and uses its sibling [controller](../eeprom/case.py). Each exchange starts with the same five queued F jobs. The controller supplies the address, pointer and write data. For reads it releases SDA for each data bit. The only image difference is the XOR operand in [B](B.asm), changed from `00` to `FF`. B sends 8N1, least significant bit first, at 60 clocks per bit.

[The wire decoder](../eeprom/monitor.py) reconstructs ownership, START, repeated START, data, ACKs and STOP from external drives on UIO3/5 and the captured output enables. Only its local view of host UI0–2 is set to idle during the swap. The original schedule and UO0 replies go through the [host checker](../../../fixture.py).

The matched trials require identical external inputs except UI0–2 and identical outputs except UO0 on **every clock**. The printed SHA-256 covers UO masked by FE, all UIO enables and all UIO data, in that order. A negative control delays the first target ACK by one tick in a copy of the swap capture. It still passes the wire decoder with identical bytes and ACK bits. The exact comparison must reject it at the changed tick.

This is [volatile EEPROM emulation](../eeprom/README.md) with scripted peers and ideal pull-ups. Reset erases the page. The result covers the scheduled digital timings and one B replacement.
