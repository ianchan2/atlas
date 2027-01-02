# Two chips and a travelling byte

Can twelve lanes keep a conversation going after both hosts stop? Connect two copies of the unmodified Atlas wrapper to each other. Give each a different clock. Load both through the usual serial interface, set up three routes per chip and leave both hosts idle. The only things that happen outside Atlas from then on are four input messages and one deliberate error.

[Follow each transmission](../../Atlas.html#ring) in the offline viewer. The final message starts at FD hex and travels six hops. On the next addition DB plus 25 wraps to zero, ending the trip.

![The six data bursts carry 22, 47, 6C, 91, B6 and DB in hex, each followed by its complement.](../../docs/relay.svg)

## What keeps it going

A falling strobe wakes a receiver. Its program samples one byte and the bitwise complement. A mismatch returns zero. A hardware route passes the result to a transmitter on the same chip, which discards zero. Otherwise it adds 37 modulo 256. If that result is nonzero, the transmitter sends it and its complement in a different line code. Each transmitter has a local result sink. No host credits, instruction changes or result drains are needed during the exchange.

| Local receiver | Trigger and data inputs | Local transmitter | Strobe and data outputs | Remote receiver |
|---|---|---|---|---|
| A reads Manchester | UI3 and UI4 | B sends two 8N1 UART bytes | UO4 and UIO4 | C |
| C reads UART | UI7 and UIO6 | D sends pulse widths | UO7 and UIO2 | F |
| F reads pulse widths | UIO3 and UIO5 | E sends Manchester | UO5 and UIO1 | A |

The [bench](link.sv) connects each output pair to the other wrapper, in both directions. The [programs](program.py) use 48 clocks per bit on the left and 40 on the right. The periods are 16,668 ps and 19,998 ps, with the right clock starting 527 ps later. This gives bit times of 800,064 ps and 799,920 ps. A fixed 1,800 ps delay applies to each connection. Each strobe is low for one cell. Data begins two cells after the strobe falls. UART is LSB first. The other formats send the high bit first. A one uses a quarter-cell low in the pulse format and high then low in Manchester.

## Change one input bit

| Nominal injection time | Board and byte | Transmissions with the error | Clean control |
|---|---|---:|---:|
| 4.05 ms | Left 25 | 254 | 254 |
| 4.05 ms | Right 49 | 170 | 170 |
| 8.55 ms | Left FD | 1 | 6 |
| 8.80 ms | Left FD | 6 | 6 |
| Total | Four Manchester injections | **431** | **436** |

The fixture aligns injections to a local clock boundary. At 8.55 ms the left transmitter sends 22 and DD. Only in the error run, a 40-clock inversion at the right input changes the first byte to 23. DD still arrives. The receiver rejects the pair. The next message travels all six links without a reset.

## Replay and limits

Use Python 3.10 or later at the repository root. The second command needs [Icarus and the IHP libraries](../../examples/extensions/README.md#fresh-simulations).

```sh
python3 -IB test/ring/case.py
python3 -IB test/ring/case.py --kit "$KIT" --out "$(mktemp -d)/ring"
```

The [runner](case.py) checks the cold loads, host receipts, stimulus and [recorded hashes](receipt.json). Each run covers 539,956 left clocks and 450,045 right clocks. An independent [pin decoder](validate.py) checks entire cells and idle intervals. It predicts each next strobe from the previous scheduled start, cross-clock arrival and receiver latency. The fixed latency offsets were measured on an early RTL run. That run had a shortened last Manchester half-cell. The decoder caught it and the transmitter now holds the full half-cell. Ten trace changes must fail, including a one-clock relay delay, a wrong but complementary data pair and a missing recovery.

This experiment checks one digital wiring arrangement, two phases of traffic, one clock pair and a bounded message schedule. The UART data has an extra strobe. Error handling uses only a complement check. The programs assume valid framing. Paired bit changes may go undetected. No analog rise times, metastability, real pull-ups or timing corners are modeled. A collision with a new injection is outside this schedule.
