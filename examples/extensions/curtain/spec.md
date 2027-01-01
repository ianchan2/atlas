# Curtain Call · a caption sign under backpressure

Selected 2027-01-01 03:36:30 UTC after freeze `4f345c97519f19837bec9d43a6b686f9ab66aaaf`.
This is an original digital fixture. A console sends cue numbers faster than a sign can display them. Bridge the two links during one cold boot at 60 MHz. Use map 0. After setup the management port stays silent until the test ends. No external storage or feedback wires.

## Console

UI3 selects low. UI4 idles low. UIO0 is console data in, always released by the chip. UO1 is dedicated return, idle high. Send 24 clocks, MSB first. The first rising edge is 32 ticks after selection. High and low each last 16 ticks. Extend the low after clock 16 by 64 ticks. Data is stable from the preceding fall through the rise, with the first bit set at selection. Deselect 32 ticks after the last fall. Leave at least 64 ticks between selections.

The console sends an arbitrary cue byte, its CRC-8 (polynomial 0x07, initial zero, MSB first, no reflection or final XOR), then eight zeros. Read UO1 on rises 17–24 with four ticks of setup and hold. Ignore earlier return bits. Reply in hex with `E1` for bad CRC, `E2` if two cues already await dispatch, otherwise `AC` to accept. CRC takes priority. Return to idle by 16 ticks after deselection.

Only a complete accepted request appends a cue. A cut after 4–20 clocks, with deselection on the final fall, appends nothing even after a correct CRC. No result is promised for cuts during clocks 21–24 or a shortened final hold. Identical accepted bytes represent distinct cues.

## Sign

UI5 high permits starting a cue. It starts low. Hold a started transfer to completion even if permission drops. Waiting capacity is exactly two cues **in addition** to one in flight. The peer keeps permission steady from 64 ticks before each selection until 64 ticks after deselection and avoids changing it within 64 ticks of a transfer boundary. A permitted waiting cue starts within 96 ticks of permission rising or the previous transfer ending, whichever comes later. For a newly accepted cue with no backlog, start between the final console fall and 96 ticks after deselection if permitted.

Transmit each accepted cue in order exactly once on UO4, followed by its bitwise inverse. Use 250 kbaud UART, idle high, 8N1, LSB first, exactly 240 ticks per bit. The second start immediately follows the first stop. UIO4 is an active-low open-drain busy line with ideal pull-up. Sink it 4–32 ticks before the first start, release it 0–32 ticks after the second stop ends, and leave it released at least four ticks between transfers. A transfer starts at the first UART start and ends after the second stop. Leave all other peripheral outputs idle and unused drivers off.

## Acceptance

Withhold cue values from the programmer. Queue two while blocked, overflow, damage a check byte while full and again with space, then retry. Withdraw permission partway through a transfer. Fill the freed slot during that transfer and verify another refusal. Include a cut during the return byte with space available. Resume, drain, then send a fresh cue through an empty bridge. Observe at least 5,000 quiet ticks after draining. Decode both directions, timing and all driver enables. No reset, operator intervention or management traffic during these trials. Budget 500,000 core ticks including boot. Electrical margins and arbitrary asynchronous transitions are outside this exercise.
