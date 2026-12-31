# Retry ledger

A post-freeze lab protocol for Atlas 6AD8, selected against public revision
`683c2b9abbdf56a9eb4b83e9867eb3f00278fb84`. This is an invented digital exercise.
It combines variable length, a rolling receipt, and a stop-and-wait retry.
It adds no claim of standard support, security or electrical compliance.

## Assignment

Program lane A only, map 0, at 90 MHz, within one 256-word bank. After cold
configuration and service enable there are no host transactions until the
whole sequence ends. No traffic-specific initialization or knowledge of
request order is allowed. The program must handle arbitrary payload bytes,
all legal lengths, and any allowed rate in any slot. Preserve state between
requests. A fresh cold run starts with receipt byte R = 0.

## Wire contract

All tick ranges are half open. UI3 and UI4 idle high. Each 4608-tick slot
begins with UI3 low for 24 ticks. The first byte starts on UI4 at tick 64
of that slot. Byte starts are 12T apart. T is 31, 32 or 33 core ticks,
constant within each request, representing up to ±3.125% bit-period error.
Every byte has a low start, eight data bits least significant first and a
high stop, each one T long. Extra time is high. A damaged stop is low for
that stop cell only. All input changes refer to wrapper samples, before
synchronization. Each slot contains one complete attempt, without truncation
or extra bytes. There is no separate clock or rate indication.

Request bytes in order are N, N data bytes, S, C. N must be 1 through 4.
S must be 0 or 1. C must equal CRC-8 over every preceding byte in order.
Use polynomial 0x07, initial remainder 0, shift left with MSB-first input
within each byte, no reflection, no final XOR. The check for ASCII
`123456789` is F4 hex. CRC bit order is independent of wire bit order.

- A damaged stop, invalid N or S, or wrong C invalidates the whole request,
  even a retry. Leave UIO0 released for the whole slot, retain R and remain
  ready for the next slot.
- On a valid request compare S with bit 7 of R. If different, set
  `R = (S << 7) | ((R XOR C) & 0x7F)`. If equal, retain R even if the
  payload changed. The first new sequence is 1. This one-bit rule assumes
  stop-and-wait and cannot identify old messages after a sequence wrap.
  The seven-bit digest can collide.
- In either valid case return R followed by CRC-8 of that single byte.
  The response and durable effect must agree by the end of the slot.
  Persistence here lasts only across jobs in this powered session.

Drive only UIO0, open drain with ideal pull-up. Drive low for zero and
release for one, including all idle time. The first response start must
be 340 through 480 ticks inclusive after the **start** of the C byte.
Use the same byte framing at exactly 32 ticks per cell, with the second
start 352 ticks after the first. No other drive is allowed. The requester
can discard a complete reply. No feedback about that loss reaches Atlas.

## Sealed trials

Run `vectors.json` in file order. The first trigger may occur once configured
and quiescent. Each subsequent trigger is exactly one slot later. Each
`wire_hex` gives all actual bytes, including the transmitted C. Never repair
them. A nonnegative `bad_stop_byte` selects one zero-based byte. A true
`ignore_reply` means the requester loses that reply and retries in the
next slot. The independent observer must still verify the discarded reply.

Repeat from cold with two other independent services active throughout the
same requests. The checker chooses the neighbors separately. Require
observable work and changing enables on both. Match A's data and enable
every tick against its isolated run, and the neighbors against a control
without A requests. Decode actual wire bytes, check all drive intervals
and rejects, and report first discrepancies on RTL and frozen functional
gates. State what the pins establish and what remains unobserved.
