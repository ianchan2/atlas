# Can a driver see what another protocol wrote?

Two programs give the same reply, `5a`, and both tell the host that they stored `44`. Only one stores it where the driver will look. The difference first appears on UIO5 at clock **273021**, after the host restores the original program.

## Follow one byte through lane F

1. The [Analog Devices TMC-API](https://github.com/analogdevicesinc/TMC-API/tree/a3e471ff5b852753852e31d1fb13791bdc8b05d1/tmc/ic/TMC2209) writes `41` hex to `GCONF` over UIO5. The [UART program](../interop/node.asm) runs on F with its bus pin changed to UIO5.
2. The host pauses F and loads [Draw](../draw/spec.md) group 67, lane F. A bad check on `d2` leaves UIO5 released and returns `41` to the host. A valid request on UIO3 writes `44`. Its pulse-width reply on UIO5 encodes `44 XOR 41 XOR 5f = 5a`.
3. [Rollback](../../docs/host.md#replacing-one-program) restores the UART code. Its private bytes persist. The [client](client.c) asks `tmc2209_fieldWrite` to set bit 3. The driver reads the current byte, changes that bit and sends a new write. A separate register read confirms it.

| Trial | What changes | Driver reads | Driver writes | Readback |
|---|---|---|---|---|
| Live | The [compiler](../draw/language.py) emits `PSTORE 0`. | `44` | `05 01 80 00 00 00 4c 3b` | `4c` |
| Stale | One program bit changes the store to `PSTORE 1`. | `41` | `05 01 80 00 00 00 49 52` | `49` |
| Quiet | F stays idle from cold boot until the field update. | `00` | `05 01 80 00 00 00 08 d5` | `08` |

The quiet read still has a complete, valid UART reply, `05 ff 00 00 00 00 00 84`. Checking all eight bytes matters because the API can also return zero on failure.

## Watch the other five lanes

At 60 MHz the install occupies clocks 212124 through 245051. Eight zero credits per lane let A–E answer **40 requests** during that window. The five [listeners](../pace/README.md) infer different bit times from their training pulses. Together they exercise all twelve periods from 24 to 112 clocks. The first wait budget is extended to 8,192 clocks to allow for the queued credits.

Two more rounds align all six reply starts. At **256037** F starts the open-drain Draw reply. At **265701** it starts the push-pull UART reply. The [checker](bus.py) verifies each reply and all 19 peer output and enable bits against the quiet trial for 305,164 clocks. It drains and checks the host queues after each batch.

## Replay or run fresh

Run from the project root with Python 3.10 or later. The first command checks the three [recordings](capture.json) offline. For fresh RTL with lab SRAM, put Icarus Verilog on `PATH`.

```sh
python3 -IB test/bridge/case.py
work=$(mktemp -d)
python3 -IB test/bridge/case.py --rtl --out "$work/lab"
```

For the C client, point `DRIVER` to the [three pinned sources](../interop/README.md#put-the-vendor-driver-in-the-loop). This option needs `cc`. Set `KIT` to the [IHP libraries](../../examples/extensions/profile.json) under `libs.ref`.

```sh
python3 -IB test/bridge/case.py --driver "$DRIVER"
python3 -IB test/bridge/case.py --driver "$DRIVER" --kit "$KIT" --out "$work/paired" --jobs 2
```

The first driver run uses recorded pin samples. The second connects each callback to a running simulation. Without `--driver`, Python supplies the client. The three recordings match lab RTL, IHP RTL and functional gates. Host commands follow a fixed schedule and their receipts are checked afterward. This digital test covers one Draw profile and a fixed 500 kbaud register subset.
