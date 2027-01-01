# Delta strobe · frozen pre-test prediction

I used the supplied spec, programmer documentation and assembler only. F is a single 29-word page-0 entry, count 1, map 0. There is no configuration, link, service, deadline or restart. Leave the cold default deadline disabled. The complete 512-byte F bank, including padding, hashes to `a3d1ee8b015a51cc3f0151ae9c4604abb9763f34d221682470ffa2570b5570f5` with SHA-256. A–E HALTs in the assembly check merely stand in for peers.

Let P denote private byte 0, initially zero. L is the PUSH station label and S is the eight-bit snapshot. Times below are settled rising-edge ticks at 60 MHz. One tick is 1/60 microsecond. All additions to r use the package rising transition ending the low strobe.

| Condition | UIO5 | Successful terminal | New P and sole host result |
|---|---|---|---|
| w in 224–255 or 257–288 | always released | HALT at r+10 | old P |
| w = 256 and S = P | always released | HALT at r+258 | old P |
| w = 256 and S differs | reply below | PSTORE at r+592 | S |

UIO3 has OE=0 throughout. For the reply form a 17-bit sequence by concatenating a single zero, L[7:0], and (P XOR S)[7:0], each byte MSB first using P before commit. For cell i=0..16, over [r+320+16i, r+336+16i) UIO5 sinks low (OE=1, data=0) for zero and releases (OE=0) for one. It releases at all other times, including r+592. A released wire reads high under the specified pull-up. Adjacent equal symbols need no transition. No high drive, no extra response, no fault. Label changes alone cannot cause a reply. The last possible terminal is c+1232, before the next PUSH. A host POP must snapshot after the terminal for the new result.

## Timing argument

* The first WAIT polls at START+2 for 512 ticks. With normal prompt launch it covers the package low arriving at t+3 for the whole 64..384 range. In fact any START between c and c+65 works. Its following STAMP records the match. The high WAIT starts at t+7, matching at r+3 after w−4 ticks, within its 384-tick budget. UIO synchronization and job origin cancel in the timestamp difference. Comparing the two low bytes via XOR admits multiples of 256, exactly one allowed width. The match after high gives STAMP at r+4, then X_TLO, X_XOR_RX and JXZ at r+7. Invalid widths go straight to PLOAD, RX_X, HALT without sampling data.
* The taken branch costs two ticks. DELAY 54 at r+9 puts the first TAKE at r+63. Eight issues 24 ticks apart sample package ticks r+60+24i for i=0..7, the centers of the 24-tick cells. The TAKEs overwrite all eight bits of RX. The last LOOP falls through in one tick. PLOAD at r+254 and XOR at r+255 produce the mask in X, leaving S in RX. The zero branch at r+256 bypasses drive and store.
* A changed snapshot gives PAYLOAD at r+257, DELAY 62 at r+258 and the start PIN at r+320. SEND issues at r+336+16i for L and r+464+16i for the mask. SEND holds 14 ticks, the taken LOOP takes two. The final fall-through of each loop saves one tick for TX_X at r+463 or X_RX at r+591. PSTORE at r+592 simultaneously publishes S, commits S and releases the pad.

This prediction assumes the documented synchronous digital input delay, accepted PUSH, available queue capacity, continuous enable, no reset and a fault-free unpaused F. The program does not check data integrity or detect out-of-scope pulses that alias modulo 256. Missing edges can fault on poll timeout. No analog timing or metastability prediction.

## Development record

First assembly and first model run passed without revisions. The assembler warns of input-dependent polling and branching, so its 13..1489 generic path bounds do not establish the external schedule. `python3 -B assemble.py` reproduces the numeric listing and byte round-trip. `python3 -B timing.py` checks the decoded instructions against the formulas above with illustrative START=c+4. It covers all 20,865 gap/width pairs at one changed snapshot and all 65,536 old/new byte pairs at one valid arrival with varying labels, not their Cartesian product. This is a programmer-side arithmetic model only. No challenge vectors, RTL, gate runs or peer programs were available to me.
