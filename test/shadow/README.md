# Learn an I²C reply on the chip

Take a recording of a sensor being read. Let Atlas listen once. Disconnect the original device. The next time the controller asks, does the answer come from Atlas?

Two [SHT21 recordings](../learn/windows.json) contain direct reads of address **40 hex**. One returned **3A**, the other **54**. I ran the same program twice and changed only the lesson. The next controller requests were identical. The simulated chip answered **3A** in the first run and **54** in the second, even when the controller changed speed.

[Compare the traces](../../Atlas.html#shadow) or run `python3 -IB test/shadow/case.py` in the project root.

## Where the table comes from

There is no table in the boot image. A falling strobe on UI7 arms C before START. Connect SCL to UIO7 and UIO3, SDA to UIO6 and UIO5, with pull-ups. C listens. F can pull SDA low. The host sets up a C-to-F route, a falling-edge source and a local sink. It then stays idle for **108,784 clocks** per run.

1. **Learn.** C looks up the first read address. An empty slot holds zero, which cannot equal a read address byte. On a miss, C waits for another device to acknowledge. If one does, C saves the address and routes a slot number with the high bit set. F samples the data, checks for a NACK and saves one byte in the matching slot.
2. **Serve.** On a hit C routes a number from 1 to 8. F acknowledges and clocks out the remembered value. It never receives that value from the host.
3. **Stay quiet.** An unacknowledged miss, a write or a ninth device after the table fills produces no Atlas response. The other devices can still use the bus.

The [firmware generator](firmware.py) uses 147 words on C for the directory and 122 on F for the data. Each has its own SRAM and eight private bytes. Only the slot decision crosses the internal route. The frame strobe and the clock and data wires are external connections.

## Why the acknowledgment moved

The first program finished selecting the data byte before acknowledging. At 400 kHz, slots seven and eight asserted ACK nine and fifteen core ticks after the clock fell. Moving the slot selection into the ACK period made that delay **four ticks** on every hit in the test. C still needs to find the address in time. Shortening SCL high indefinitely will break that assumption.

## Read the evidence

The [harness](case.py) plays the original digital run lengths at 60 MHz, rounding cumulative sample boundaries to whole clocks. See the [recording source and selection](../learn/README.md#what-the-compiler-learned). It pads the idle interval so the controller inputs are identical from tick 227624 onward.

In each run the controller tries the learned address at two speeds, probes a missing device and tries a write. Seven scripted instruments then fill the remaining slots, including replies 00 and FF. A ninth instrument answers once while the table is full. After that instrument leaves, its address goes unanswered. The controller reads the original eight in reverse order and revisits the sensor.

The [two captures](receipt.json) differ on **5,600 clocks**. Every difference is the SDA output enable. The first is at tick **229416**. Checking the first output against the second lesson must fail there. Each run checks 11 readbacks, every nonserial output and enable, the host receipts and both diagnostic words.

For new RTL and functional gate simulations use the [IHP setup](../../examples/extensions/README.md#fresh-simulations).

```sh
out=$(mktemp -d)
python3 -IB test/shadow/case.py --kit "$KIT" --out "$out/probe"
```

This is a one-byte direct-read target with an external frame strobe. The caller must remove the original responder before asking again. It cannot share a learned address with a second responder, process arbitrary register commands or infer a sensor's behavior over time. The lesson must finish correctly. C commits the address before F receives the whole byte, so after an interrupted lesson or a fault, reset and retrain. Use the [host compiler](../learn/README.md) for the separate command and multi-byte experiment.

## Independent controller

Use `python3 -IB test/shadow/sweep.py` with Verilator 5, Make and a C++ compiler. A separate programmer wrote the [controller](sweep.cpp) without the Python harness. It cold-loads the image through the pins 256 times. Every slot sees all 112 addresses from 08 through 77 hex and all 256 byte values. These are separate coverage counts. They leave many address and value combinations untested.

The two-state wrapper with the lab SRAM ran for **77,090,011 clocks**. The controller observed 2,304 instrument reads including 256 ninth devices, 2,559 unanswered probes and 2,048 Atlas replies. The 152 clock periods cover 100 to 400 kHz. The latest SDA transition occurred on the fifth sample of SCL low. Counting the first low sample as tick zero gives the same four-tick delay as the Python check. At least 85 full low samples followed before SCL rose. These are digital observations with ideal wires.
