# Curtain Call

A console can send cues faster than a sign can display them. What should it hear when the queue is full **and** its check byte is wrong?

Run from the repository root with Python 3.10 or later.

```sh
python3 -IB examples/extensions/run.py curtain
```

Compare `d6/2c>e2` and `5b/06>e1` in the [decision log](capture/decision.txt). Each entry gives the cue, received check byte and reply in hex. Two cues are waiting in both cases. The valid request gets `E2` for a full queue. The bad CRC takes priority and gets `E1`.

In [Sign · Withdraw permission](../../../Atlas.html#signals), UI5 falls at tick 201,530, 300 clocks into the transfer. B finishes sending `92` and its inverse on UO4. Starting that transfer freed a queue slot. In **Cut the reply**, the console deselects after bit 20. The partial reply to `A9` leaves that slot free for the `D6` retry. The sign later receives `5B` twice.

## What was withheld?

Three separate AI sessions selected the [task](spec.md), wrote the [program](boot.asm) and built the [peer](case.py). The programmer saw the rules, programming manuals and tools. It never saw the cue values, RTL or checker. The peer never saw the program or its [timing prediction](prediction.md). The task was fixed at 03:36:30 UTC on 1 January 2027, the program and prediction at 03:38:38 and the peer at 03:42:11. Simulation began at 03:44:29. All times come from local logs.

The first image used 37 words on A and 17 on B. It passed on both RTL and functional gates. Setup took 197,204 clocks, four more than predicted. The management port stayed idle after setup. All seven two-byte transfers started as predicted, 10 core clocks after a grant, 864 after console selection or 13 after the previous transfer’s final stop bit ended. B pulled busy low six clocks before the first start bit and released it at the end of the second stop bit. The checker exempts the grant that starts a transfer from the task’s 64-clock guard. All other permission changes respected the guard.

An independent review flipped UO1 at tick 202,315. The original observer ignored partial replies. The revised checker compares the ten provisional bits across cuts 17–20 with four ticks of margin on both sides. It rejects the one-tick flip and a full nine-tick inversion. The [same recordings](capture/receipt.json) cover every cut length from 4 to 20 and 6,730 silent clocks after the last transfer. No guarantee extends to cuts 21–24, shortened holds or arbitrary edge phase.

Use the [simulator setup](../README.md#fresh-simulations) with `curtain` to repeat both models.
