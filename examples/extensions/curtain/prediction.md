# Curtain Call prediction before simulation

I had the task, manuals and programmer tools only. No traffic values or traces.
First image, assembled with `python3 -IB atlas_asm.py boot.asm --armed`.
Header `6A D8 11 11 11 00`, 3,078 bytes, boot tag `DCCD`, image SHA-256
`95c785c4d7a1884c83abf4fd2e31179f3bfc9f74ead88ad72e4cd677fc7aca71`.
Use the documented cold boot, verify echo and ACK, then listener arm
`0054B` (18 bits) with UI3 high and UI5 low. Require ACK. At four ticks
per strobe the documented setup uses 197,200 ticks including arm and idle
windows, leaving 302,800. Keep default page 0 and deadlines disabled.
A uses 37 words, B 17, C–F one idle HALT each, 58 of 1,536 active words.
No host intervention or extra jobs. Only UIO4 may ever drive, and only low.

## Console

Ticks relative to selection at 0. I count settled outputs on the issue
edge and use the documented UI and UIO pipeline delays of 2 and 3 ticks.
Clock rises are at 32i for i=1..16 and 32i+64 for i=17..24. Falls are
16 ticks later. WAIT sees a rise at +2 and TAKE at +3 captures the data
at the physical rise. After bit 8 I fold the cue MSB first with CRC8
then save the original in the unused high CRC byte. The next eight
samples overwrite RX with the received check. At 533 X becomes their
check XOR. For a matching CRC I predict STATUS_LOAD at 536. Occupancy
is evaluated at that snapshot, so a later departure cannot upgrade a
refusal. There is no second producer to take an offered place.

I expect UO1 high before reply. First SEND is at 538 for E1 (any bad
CRC, even when full), 542 for E2 (good CRC and tail valid) or 541 for AC
(good with room). All start with 1. Remaining bits change if needed at
629 + 32j for j=0..6, MSB first, giving 11 ticks before each sampling
rise and at least 21 ticks until the next possible change. Only AC
leaves X zero. E1 and E2 HALT at 853. AC restores the original cue
and commits slot 0 plus one pending send at 855, seven ticks after the
last fall and before deselection at 880. Termination idles UO1 high.
A cut through clock 20 aborts on synchronized high select, about two
ticks after the cut, without publication even if AC has started.
No claim for shortened final holds. The assembler cannot prove A's
polling path statically. No execution faults expected on legal traces.

## Sign

I predict FIFO order and one transmission per completed AC, duplicates
included. Two pending cues fit beyond the current transfer. Starting B
frees a place. Permission falling does not interrupt an active waveform.
Relative to B launch, UIO4 sinks from +2 through +4807 inclusive.
UO4 starts low at +8 and +2408. Each byte is a start, eight LSB-first
bits and a high stop, 240 ticks per bit including the two ticks of a
taken LOOP or one tick of fallthrough plus DELAY 1. The second byte
is the first XOR FF. Busy releases at +4808, exactly at the end of the
last stop. HALT at +4812 agrees with the assembler. Idle UO4 is high.

Assuming launch on first eligibility, two ticks from a permission rise
to launch, and one tick from publication or HALT to launch, I predict
the first start 10 ticks after a grant with backlog, at 864 for a fresh
unblocked cue, or 13 ticks after the previous stop ends when continuing
a backlog. These inter-job offsets are predictions from the manuals.
Idle holds indefinitely with no extra transmissions after draining.
