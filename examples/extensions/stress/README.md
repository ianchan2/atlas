# One clock across the limit

At tick **457,657** lane F must release SDA on watchdog expiry as B starts a UART reply. This test uses one 60 MHz boot, **493,308 clocks** and seed `0xA452B8`. Both receivers decide on chip. The host always queues F jobs 0 through 4 and one zero per B request before each window. No replies steer either peer.

From the repository root, run the [software prediction](sanity.py) or check a capture with the [extension runner](../README.md).

    python3 -IB examples/extensions/stress/sanity.py
    python3 -IB examples/extensions/stress/case.py make INPUT_DIR
    python3 -IB examples/extensions/stress/case.py check INPUT_DIR TRACE

## What must happen

* **F** runs the unchanged [EEPROM firmware](../eeprom/F.asm) on UIO3/5. Zero-based windows 1 and 3 clock the same write, even past NACK. The first SCL rise at START +1028 misses the CAP budget. At +1027 all four bytes get ACKs and the page becomes `B8 0D`.
* In 23 windows require five commits, ten repeated-START reads (31 bytes), one refused read address and seven faults. Timeout 1 covers the missed edge, one-byte STOP, mid-byte abort and late STOP. Overflow with either leading bit gives 2. After 45 ACKed bytes, stall SCL low on a zero. Job 1 begins 11 ticks after the final pointer bit rises. Fault 3 must release SDA exactly 65,536 ticks later. The next read after **each** fault checks the intact page.
* **[B](B.asm)** accepts 8N1 on UI5 and returns CRC-8 on UO4 at +662 ticks. Start widths 30/31 and stop rises +571/+570 straddle the samples. Require 26 replies and three silent TEST faults.
* Require [diagnostics and recovery](../../../docs/host.md#services-and-faults) on both lanes. Reject ten premature purges and four clears with queued work. Drain through each error, purge, verify the fault persists, clear and verify idle.

[Pin checks](observe.py) cover ownership, low-phase glitches, bytes, ninth bits, UART output and seven mutations. [Timing](../../../docs/isa.md) uses sampled digital ticks. Ordinary SCL periods span 150–161 ticks. These synthetic peers exclude analog margins, multi-controller traffic and general bus recovery. The software prediction assumes host grants and models only the instructions used here.
