# Lane A programming record

Started 2026-12-31 18:40:44 UTC at the first kit read. Used only the sealed
kit, its assembler and fixture, and Python 3 standard library. The first
47-word assembly passed, as did the first prediction run. No assembly or
prediction failure or correction preceded this handoff. A hardware run is
still required. The programming work was mapping synchronized DDR capture,
preserving the tag through the final check, balancing loop exits against the
next byte load, and modeling the resulting issue schedule.

## Host contract

Use `fixture.join({'A': fragment})` for isolation. Add the other lane as
another key for concurrency. Map 0, entry 0, count 1, ordinary queue, free
running, default open-drain launch mode, no deadline, no routes or events on A.
Hold UI3 and UI4 high before each job. Externally pull UIO0 high.

1. With A drained, PUSH one 00 using `host.transaction('A', tx=0)`. Require
   ACK and TX grant. The predicted START is the first eligible core edge
   after the committed PUSH, i.e. one tick after the frame close returned
   by Bench.cmd. Validate this convention on the wrapper. Never queue ahead.
2. Keep observing all 1,200 ticks even after an early rejection. Then POP
   once, requiring ACK and RX grant. A successful relay returns the tag.
   A failed field check returns FF as an ordinary byte without driving a
   reply. A missing edge yields fault byte 01, error set.
3. If the POP reports a fault, require the timeout code and clear it
   with `host.service('A', 9)` after the POP, requiring ACK. On a normal
   result allow the same 96 ticks idle. This routine depends on the
   received status only. Stop on unexpected or uncertain receipts.

## Predictions

Run `python3 -IB answer/predict.py` from the kit root and compare stdout
with `answer/expected.json`. All ticks are relative to START. `tx_edges`
alternates falling then rising UO1. `bits` gives resolved UIO0 at those
edges. `tx_data_changes` lists [tick, resolved level] from initial high,
with 0 driven low and 1 released. `done` is terminal or timeout tick.
`byte` and `error` are the expected POP fields.

A CAP sees an input edge two ticks after the pad. After the 24th edge,
the last LOOP falls through, X checks 6F, the taken branch refills, and
the saved tag is restored. The first data setup is at input +10 and the
first clock at +18. Every pair takes 32 ticks including a two-tick branch
or a one-tick fallthrough and one byte load. Data changes eight ticks
before its edge. HALT is eight ticks after the last output edge.

The twelve trials predict seven replies, four FF rejects and one timeout,
latest finish 883. The model also exercises each of 16 tags with no error,
each single-bit flip and each even cut from 2 to 22 bits on one gap pattern
(576 extra predictions). A flipped tag is forwarded as received. No CRC is
applied. CRC_LO_X serves only as temporary storage. The 1,200-tick bound is
for the specified inputs. The assembler's general successful-path upper
bound is 2,020 ticks with deliberately late poll matches.

Finished 2026-12-31 18:42:13 UTC before sealing.
