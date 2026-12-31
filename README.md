# Atlas

Atlas is a programmable I/O engine for Tiny Tapeout. Six little machines share a clock. Each has its own program, pin timing and queues. While one waits for an edge and another shifts a byte, the host can replace a third program.

**Can we change a program without moving an edge on another pin?**

Give lane F the byte `96` in hex. It sends the byte back. Now change one operand in its [sixteen instructions](docs/F-new.asm).

```diff
 X_PAYLOAD
-XORI 0
+XORI 255
 RX_X
 TX_X
```

We can check the result on the wire. Five other lanes are running during the update. Lane C responds three clocks after its input rises, with or without the update.

![Input edges and responses during a program update](docs/first.svg)

## Try it

From the root of this directory with Python 3.10 or newer, run `python3 -IB replay.py`. It assembles both programs and checks a saved gate simulation against the inputs and the RTL capture digest. It runs offline with just the standard library.

```text
Loaded two images. Checked 325,966 sampled clocks.
F returned 0x96 before the change and 0x69 after it.
A-E matched the control for 41,000 clocks, including 32,922 during the update.
Rejected 5 deliberate errors.
```

For the full walkthrough open `Atlas.html` locally and select **Interactive**. You can step through F, zoom into the floorplan or follow a read from a physical memory.

Open the [pin trace](docs/inspect.html) under **Pin timing**. Select C, then **Later inputs**. Moving the input by 21 clocks moves the output by 21 clocks. Replacing F leaves it alone.

## Read on

- [How it works](docs/guide.md) follows a byte into a lane and an edge back out.
- [Write your first program](docs/first-program.md), then [try UART, SPI and I²C](docs/peripherals.md).
- [Program a lane](docs/lanes.md) with the [instruction set](docs/isa.md) and [host interface](docs/host.md).
- [Explore the examples](docs/catalogue.md) or [read the USB token program](docs/usb.md).
- [Check the experiments](docs/verification.md) and [inspect the physical results](docs/physical.md).
- [How the design changed](docs/history.md) and [how we used AI](docs/method.md).

These are digital simulations and extracted timing reports. No fabricated chip has been measured.
