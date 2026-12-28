# Three private lanes with a shared verified loader

**M2 implementation direction.** The owner selected three lanes and approved starting RTL after reviewing the architecture. The local A626 wire format, timing choices and example programs remain subject to implementation review. This record supersedes the [two-engine comparison](001-engines.md) and [draft pin proposal](002-review.md).

Each lane can issue on every core tick without waiting for a shared execution slot. We pay for three asynchronous 64×16 stores, three control paths and three sets of queues. Load and execution use the same program read port at different times. All 3,072 program bits must be loaded and checked before GO. No PLL, crossbar, paired capture extension or extra CS guard is included. A fourth lane would have to share or repartition the existing pins and pass a new area and timing check.

## Walk through the first SPI byte

Use [the A program](../../tools/programs.py) with one byte per job and TX 0x96. A local tick of 0 is START. During the host frame the final strobe rises at 155, host CS_n rises at 165, the request commits at 168 and the earliest START is 169. GO alone never launches a job.

| Tick, fast path | Observable event |
|---|---|
| 1 | TAKE looks back two clocks to ui4 at tick −1. A low selects fast. It holds for nine clocks. |
| 10, 11 | Copy RX to X, then pull SPI CS_n low. |
| 18, 19 | PAYLOAD copies 0x96 to TX. SEND 0x2414 drives MOSI high and shifts TX to 0x2C once. The 21 clocks include issue. |
| 40, 41 | JXZ skips a delay. SCK rises. With ui4 high, DELAY adds 30 clocks and SCK rises at 71. |
| 43 | TAKE samples MISO as it stood at tick 41. The bit enters RX. |
| 70, 71 | JXZ skips the second delay, SCK falls. A 60-tick bit period is 1 MHz. |
| 78, 79 | LOOP returns to SEND. The next MOSI bit is zero. |
| 461, 491 | Eighth rising and falling edges. RX now contains the peer byte. |
| 521, 533 | Release CS_n. HALT publishes the byte and returns the lane to idle. |

For eight bytes, NEXT stages a result at byte boundaries and advances the payload without releasing CS_n. The [pin test](../../test/test.py) checks that even a POP snapshot one clock before HALT sees no partial result. It also checks a result exactly on HALT.

## Timing and ownership constraints

External dedicated inputs use the sample from two ticks earlier. U inputs use three. If our own registered U output changes after edge n, the first raw pad sample can be at n+1. Its earliest observation is n+4 in the ideal feedback harness. [Holding for only three clocks](../../test/feedback.py) produces fault 2. Physical delays may require more.

The nominal host cadence is 16 strobes per 180 clocks including gaps. That gives at most 333,333 complete transactions/s at 60 MHz across all lanes. A combined operation can push and pop one byte each on the selected lane. A refused operation also consumes a transaction. The 1–8 byte reservation limits one uninterrupted job. The host needs a verified live session to resolve a lost receipt. Keep one non-repeatable write outstanding and reconcile with the peer on uncertain outcomes.

Use a dedicated connection for any device requiring fast turnaround until OE release is independently verified. Do not infer safe shared SPI target behavior from controller tests. I²C write fixtures assume ideal pull-ups. A stalled receiver can cause a timeout without a valid STOP. The [verification record](../verification.md) describes the remaining physical and protocol checks.
