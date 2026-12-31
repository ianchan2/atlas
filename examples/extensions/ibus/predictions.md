# Predictions before any wrapper run

Use `fixture.join({'A': Path('A.asm').read_text(), ...})` with pin map 0, disarmed, entry 0, count 1, no deadline, 60 MHz, one sample byte per job. No other pads, configuration, links, private bytes, interrupts or host intervention required. A needs an idle-high, pulled-up UIO0. Its only writes pull low or release. All dedicated outputs stay idle. A second lane using its own resources should leave A's pin timing and results unchanged.

## Response and terminal tick

Let B1 through B4 denote the actual external start ticks of each request byte, after rounding. Let Mj = Bj + 3 be the synchronized start. All valid replies start at T = B4 + 11208. All entries below are hexadecimal bytes. Each result is an ordinary successful result.

| Request | Expected response | Result | HALT |
|---|---|---|---|
| 04 81 7A FF | 04 81 7A FF | 81 | T + 20833 |
| 04 91 6A FF | 06 91 01 02 65 FF | 91 | T + 31251 |
| 04 A1 5A FF | 06 A1 s 02 lo hi | A1 | T + 31252 |

The sample encodes 512 + s. Let q = 0xA9 + s. Then lo = 255 − (q mod 256), hi = FF for s ≤ 86 and FE otherwise. At s = 86 and 87 the transmitted check changes from 00 FF to FF FE. For s ≥ 128 a carry is certain. For smaller s, bit 7 of s + 41 detects exactly the remaining carries. The program uses the two codec remainder bytes as temporary registers only.

## Timing derivation

- WAIT begins at START + 4 and allows 1280 ticks. Each new byte starts a fresh timing reference. Relative to Mj, TEST checks start at 260, TAKE samples at 781 + 521i for i = 0…7, TEST checks stop at 4948 and the caller continues at 4951. The three-tick input delay applies to both the start and samples. At either clock tolerance extreme the stop sample stays more than 200 ticks from either stop boundary. The next WAIT is already polling before the earliest new start.
- At M4 + 4955 the command is restored. The two large delays begin at offsets 4960, 4962 or 4976 for discovery, identification or measurement. All carry branches take 11 ticks. The first start PIN issues at M4 + 11205. The resulting turnaround from the external stop end is 5947–6052 ticks including rounding.
- Byte j (zero-based) starts at T + 5209j, plus one tick only for the last measurement byte. Relative to each byte, the low start begins at 0, data bits at 521(i + 1), and release for stop at 4688. Each call returns to the caller at 5206 from the byte start. The largest boundary displacement is under 6 ticks from the requested grid. The wire stays released beyond HALT. Latest valid finish is START + 59441.
- Independent of the response arithmetic, assembler analysis bounds successful paths at 4960–62455 ticks. It cannot supply an exact deadline because branching, polling and TEST are conditional. Entry 0 uses 111 of 256 words including both subroutines. See `listing.txt` for bank identity and addresses. Recreate with `python3 -IB listing.py`.

## Rejection

No reply or partial drive on rejection. First detected error wins. Allow the external poll to finish before launching another job, even if rejection was early.

| First failure | Expected record | Terminal tick |
|---|---|---|
| Length other than 4 | Successful byte 00 | M1 + 4956 |
| Unsupported command or address | Successful byte 00 | M2 + 4963 |
| Low check byte incorrect | Successful byte 00 | M3 + 4957 |
| High check byte incorrect | Successful byte 00 | M4 + 4958 |
| Low stop in any consumed byte | Level fault 2 | Mj + 4948 |
| Last byte absent after valid prefix | Timeout fault 1 | M3 + 6236 |

A failed start-centre test also faults 2 at Mj + 260. Drain the result or error and clear any sticky fault before the next job. The program assumes the specified single-poll framing, ideal pull-up and synchronous digital pin model. No electrical behavior or tolerance beyond the task is predicted.
