# A stepper driver talks to Atlas

The [Analog Devices TMC-API](https://github.com/analogdevicesinc/TMC-API/tree/a3e471ff5b852753852e31d1fb13791bdc8b05d1/tmc/ic/TMC2209) sets one bit in a register. To preserve the others, its C function `tmc2209_fieldWrite` first **reads the old value from UIO0**. Atlas answers `41` in hex. The driver writes `49` back over that same pin. Two more field updates leave `45` in lane A’s private byte 0.

Lane A [runs 132 words](node.asm). The host grants one job per datagram and reads its status. The credit byte carries no register data.

## Check the recording

From the project root with Python 3.10 or later, run

```sh
python3 -IB test/interop/case.py
```

Python rebuilds the stimulus and checks the [recording](pins.hex.gz), [hashes](capture.json) and [20 exchanges](exchanges.csv) offline. The lab RTL, IHP RTL and functional gates agreed on all 562,976 clocks. Ten reads replied, four writes committed and six requests failed. All 20 follow-up host reads found the queue empty.

For fresh RTL with [lab SRAM](../../examples/lab_memory.sv), put Icarus Verilog on `PATH`. Replace `--rtl` with `--kit "$KIT"` to run IHP RTL and gates, setting `KIT` to the [pinned](../../examples/extensions/profile.json) `libs.ref` directory.

```sh
work=$(mktemp -d)
python3 -IB test/interop/case.py --rtl --out "$work/rtl"
```

## Put the vendor driver in the loop

This optional check needs a C11 compiler named `cc`. Fetch the upstream files separately, preserving line endings and the [MIT license](https://github.com/analogdevicesinc/TMC-API/blob/a3e471ff5b852753852e31d1fb13791bdc8b05d1/LICENSE).

```sh
work=$(mktemp -d)
rev=a3e471ff5b852753852e31d1fb13791bdc8b05d1
api=https://raw.githubusercontent.com/analogdevicesinc/TMC-API/$rev
curl -fsSL "$api/LICENSE" -o "$work/LICENSE"
for f in TMC2209.c TMC2209.h TMC2209_HW_Abstraction.h
do
    curl -fsSL "$api/tmc/ic/TMC2209/$f" -o "$work/$f"
done
python3 -IB test/interop/case.py --driver "$work"
python3 -IB test/interop/case.py --driver "$work" --rtl --out "$work/live"
```

[The adapter](transport.py) checks all three SHA-256 hashes before compiling the unmodified library with [the client](client.c). The first Python command replays sampled replies. With `--rtl` or `--kit`, each UART callback sends its request to the [simulator](stream.sv) and waits for the sampled reply.

## Follow the damaged write

In `write-crc`, the fixture flips a CRC bit after the driver builds the write. Atlas holds the proposed byte in the unused upper half of its CRC register until the check passes. Here it skips `PSTORE`, so `preserved` reads `49` again.

Try changing `PSTORE 0` to `PSTORE 1` in a scratch copy and rerun `--rtl` with a new output directory. The seed write still reports success. At clock 247105 the first field update reads a zero where bit 0 of `41` should be high.

| Host status (hex) | What happened |
|---|---|
| `52` | A read drove eight reply bytes. In `reply-crc`, the adapter corrupts the sampled CRC before passing it to the driver. The driver returns zero and the retry reads `49`. |
| `57` | A write committed silently. |
| `ee` | A damaged request CRC, different node, unsupported register or oversized write left UIO0 released. |
| `02` with fault | A bad stop bit stopped A. The host drained the fault and cleared it before the next read. |

At 60 MHz each 500 kbaud 8N1 bit lasts 120 clocks. For the first read, UIO0 starts driving at tick 203073, eight bit times after the request. It releases at 213153, four bit times after the last stop bit. A pull-up hides a late release. The [checker](case.py) tests the enable every clock and rejects a one-clock extension.

This fixture implements a [TMC2209 UART subset](https://www.analog.com/media/en/technical-documentation/data-sheets/TMC2209_datasheet_rev1.09.pdf#page=18) at node 1 with fixed baud, synthetic `IOIN=21000004` and just the low byte of `GCONF`. It omits automatic baud detection, the write counter, motor behavior and electrical timing.
