# One register, two buses, five neighbors

Write **35** over I²C. Replace the program on F. Read **35** over HDQ, XOR the reply with **C1** and write **F4** back. Restore the I²C program. The first I²C read now returns **F4**. Both programs use private slot 0 and the same open-drain data pin, UIO5.

## Run it

From the repository root, replay the [saved results](receipt.json) with Python 3.10 or newer. This rebuilds the firmware and stimuli, checks the recorded digests and decodes the pins.

```sh
python3 -IB test/continuity/case.py
```

For a fresh experiment, choose two bytes. The second is a **nonzero** XOR mask so a stale reply is distinguishable. Use [Icarus and the matching IHP models](../../examples/extensions/README.md#fresh-simulations).

```sh
work=$(mktemp -d)
python3 -IB test/continuity/case.py --out "$work/run" --kit "$KIT" \
    --bin "$(dirname "$(command -v iverilog)")" --pair 0x12,0x34
python3 -IB test/continuity/case.py --saved "$work/run" --pair 0x12,0x34
```

Expect **26** in the final read. Repeat `--pair` to test more inputs in the same run. Omit it to repeat all four recorded cases and compare with the saved results. Each fresh run includes a quiet control and simulates both RTL and functional gates. Gate simulation can take several minutes per case. The replay needs no PDK.

## What travels on the wire

| Initial I²C write | I²C after refusal | First HDQ reply | Client mask | HDQ write and read | I²C after rollback |
|---|---|---|---|---|---|
| 35 | 35 | 35 | C1 | F4 | F4 |
| 35 | 35 | 35 | FF | CA | CA |
| CA | CA | CA | A5 | 6F | 6F |
| 00 | 00 | 00 | FF | FF | FF |

All bytes are hexadecimal. The [client](pins.sv) times the first eight returned low pulses on the resolved wire. It computes each outgoing data bit from that observation and the mask. The stimulus supplies the mask. The client gets the register value from UIO5 alone. The host receives job results but every F launch carries zero. The [runner](case.py) compares reset, enable and all UI inputs at every clock against the same reference schedule across all four cases. Only the external client changes.

1. The original [46-word I²C target](../../examples/extensions/i2c_target/F.asm) uses address `0x52`, SCL on UIO3 and a 100 kHz controller. After the write, flip the last bit of the replacement tag. Check the full echo, low ACK and unchanged bank status. Resume and read the old byte.
2. Install the [48-word HDQ8 target](HDQ.asm). The diagnostic changes from `05` to `35` for bank 1 with a backup. Attempt to write `6B` to register `0x2C`. Interrupt a three-bit command with BREAK and read that same foreign address. The target must stay silent. Interrupt a write to `0x2D` after four data bits, issue BREAK, then read `0x2D` within the **same job**. Its reply must still contain the initial byte.
3. Send the dependent write and read it back over HDQ. [Roll back the code](../../docs/host.md#replacing-one-program), check diagnostic `05`, resume and read over I²C. The [receipt checks](checks.py) verify host phase, parity, grants, bank echoes, status, returned bytes and empty queues.

## Timing and controls

One 8 MHz clock drives the whole run. F is independent and unlinked. Its receive queue is drained before each pause. Times below run from the host pause ACK to the resume ACK, including the diagnostic and cache read. The drain, subsequent job launch and external transaction are outside those intervals.

| Operation | Pause ACK tick | Resume ACK tick | Paused clocks | Time |
|---|---:|---:|---:|---:|
| Reject damaged image | 202979 | 236195 | 33216 | 4.152 ms |
| Install HDQ | 238237 | 271453 | 33216 | 4.152 ms |
| Restore I²C | 448085 | 448469 | 384 | 48 µs |

The [pin decoder](observe.py) checks address, direction, SDA ownership, ACKs and STOP. HDQ uses [TI SLUA408A, Figures 1–4 and Table 1](https://www.ti.com/lit/an/slua408a/slua408a.pdf). The command and data travel LSB first. One and zero pulses last 40 and 120 µs. Each bit takes 210 µs. BREAK lasts 220 µs with 55 µs recovery. The first target fall was 1,683 clocks (210.375 µs) from the falling edge of the R/W bit, within 190–320 µs.

The longest job spans two BREAK sequences, a 12-bit interrupted write and a 16-bit read. From arm ACK to successful result ACK it took 51,632 clocks, including idle margins and host overhead. That bounds the observed job below the [65,536-clock watchdog](../../docs/isa.md#faults). At 60 MHz, sixteen 210 µs cells alone would require 201,600 clocks.

The control boots the same image and queues the same eight bytes per UART. It leaves F and the host quiet between peer setup and drain. The 40 frames per run use 8N1 with 3,333 clocks per bit and seven extra idle clocks between frames. The checker verifies every cell and active-low busy indicator against the original launch schedule. **All 19 peer output and enable bits matched the control on all 468,630 clocks**, including data on released pads. Each saved capture matched between RTL and gates. The compressed trace stores one hexadecimal line per clock with four bytes in order — external UIO, UO, UIO enable, UIO data.

Six altered traces must fail independently. The checker substitutes the earlier legal I²C reply, adds a second driver during an HDQ low, advances the first response pulse, stretches or shortens it to an invalid 60 µs, drops a peer enable and flips released peer data.

**Limits.** These are zero-delay digital runs with ideal pull-ups on map zero. The controller arms a fresh job per completed transfer. The firmware supports a single addressed byte, bounded gaps and the tested interrupt positions. It samples pulse classes and BREAK at fixed offsets. It does not handle arbitrary pauses, electrical noise, all malformed pulses or BREAK during target transmission. The host schedules each launch and leaves room for eight queued results per peer. The exercise does not establish board margins, silicon behavior or continuous service under arbitrary load.
