<!-- SPDX-License-Identifier: Apache-2.0 -->
# Eight wire challenges

Each number is a separate 256-word lane F program, pin map 0. Run eight jobs in order without changing code. Only private byte of the same index is available, initially zero and persistent across jobs. Each job is armed about 100 ticks before time zero by one host byte, **0xAD in every job**. Return one RX byte without fault and finish before tick 3200. No edge service or CFG. All numbers decimal unless prefixed.

Use 60 MHz ticks. A = UIO3, B = UIO5. Both parties use open drain with pull-ups. A pulse means low for the stated length, released otherwise. Each job starts idle. First peer fall is at an unknown tick in 0..128. Times are exact physical ticks, intervals include the start and exclude the end. An input at t reaches an instruction at t+3, so after a waiting instruction matches, its successor issues at t+4. Output changes on issue. Leave both pins released outside specified replies.

A **clock** is a peer pulse of length 12 on A. When carrying data, B equals the bit from the clock's falling edge through the 12 ticks and is then released. Sample at the fall. Consecutive clock starts are independently spaced 44..68 ticks unless overridden. Bytes and bit strings use most significant bit first unless stated otherwise. An **output byte** holds eight successive levels on the named pin for 16 ticks each, then releases. A 1 means release.

## 0

Four peer pulses on A carry a nibble. Width 12 means 0 and width 36 means 1. Starts are 68..105 ticks apart. Return the nibble zero extended. From the last **rise** +32, send it back on A, least significant bit first, in four 32-tick cells. Each cell starts with a pulse of length 8 for 0 or 20 for 1.

## 1

The peer sends one to four groups of nine data clocks. A group's first bit means more groups follow if 1, last group if 0. Its remaining eight bits form a byte. Return the XOR of all bytes. At the final clock fall +32 pulse A for 8, then at +48 send the result as an output byte on B.

## 2

A data clock carries the operation. A 1 reads the stored byte. Return that byte and send it as an output byte on B at the operation fall +40. A 0 writes. Sixteen more data clocks carry a proposed byte and its CRC-8 (polynomial 0x07, initial zero, unreflected, no final XOR). On a match store the byte, return 0xA5 and pulse A for 24 at the final clock fall +40. On a mismatch preserve the old byte, return 0x5A and pulse A for 8 at the same time. A read never changes storage.

## 3

Eight clocks on A, spaced 64..88 ticks, arbitrate the host byte. For each 0 bit still in contention, pulse B at clock fall +16 for 24. For each 1 release B and inspect it at physical +24. A competitor can pulse B from +12 for 24 only on a 1 bit. At the first such low, lose immediately, keep both pins released for the rest of the job and return the one-based bit position of the loss. The peer can keep clocking. If all eight bits survive, pulse A at the last fall +48 for 12 and return 0.

## 4

A single peer trigger pulse on A, length 10..40, starts a free-running event train. Count triggers across jobs starting at 1 and return the count. From the trigger **rise** +48 emit exactly that many events at 96-tick intervals, without further peer clocks. Each event pulses B at its start for 32 and A at its start +16 for 32. Preserve the count for the next job.

## 5

Four peer pulses on A, length 24 and starts 72..100 ticks apart, carry four split-phase pairs. Sample B on both edges of each A pulse. B carries the first level from fall through fall +11, the second from fall +12 through fall +35, then releases. Legal pairs are 01 and 10. If all are legal, return the raw eight levels in time order as a byte and simultaneously pulse both pins for 16 at the last A rise +72. For any 00 or 11, return 0xFF and stay silent.

## 6

The peer sends one to eight tokens. Each starts with a 16-tick pulse on A. B carries a continue bit for the first 8 ticks and a route bit for the next 8, then releases. Sample at physical offsets 0 and 12 respectively. Echo **each** token at its fall +36 with a 16-tick pulse on A for route 0 or B for route 1. Continue 1 means another token starts 88..160 ticks after this one. Continue 0 ends the exchange. Return the number of pulses sent on B.

## 7

Eight data clocks carry a byte. Return the received byte. At the last fall +48 send a stuffed NRZI stream on A. Begin with line level 1. Insert a 0 immediately after each run of five input ones, including a run ending at the last bit. For each bit including insertions, toggle on 0 and hold on 1. Output the resulting level for 24 ticks per symbol. Immediately after the last symbol release A and pulse B for 12.
