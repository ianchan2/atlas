# Why the engine changed

The first design could already speak three protocols at once. We wanted to try a fourth without changing the hardware. That changed the question from “how many ports fit?” to “which resource would the fourth program have to share?”

## Three lanes, then six

Our first [three-lane implementation](https://github.com/ianchan2/jane-street-asic/commit/ca6556a1b8359bb74b2f3942708c39d5a4471feb) used 64 flip-flop words per lane. Each engine could wait on its own clock edge. [Programmable delays](https://github.com/ianchan2/jane-street-asic/commit/eaaf1adeeacba7230de0b3041e1844052c16427e) let a program change its rate after boot. A [shorter fetch path](https://github.com/ianchan2/jane-street-asic/commit/a840e4ba9c2ac916ac1f4467430d6a99c8c3e75c) helped the three-lane layout meet 60 MHz.

The [fourth lane](https://github.com/ianchan2/jane-street-asic/commit/924f4c87b061a6235489abe37caf48bb35b713fc) paid for itself when a workload had a fourth independent job. It did little for a host that still had to feed every operation. Two more lanes increased the cost of storing six copies of the program bank. We squeezed the six programs into 176 words in total. That made the long program fit in only one lane.

## The next address matters

A private [SRAM per lane](https://github.com/ianchan2/jane-street-asic/commit/e51b3b7732df55f6b0d516c43f57c35f00686304) restored equal capacity. The price was synchronous fetch. A branch now costs a refill clock. Stalls also have to preserve the pending word. We accepted that cost because a long instruction stream on A cannot take a fetch slot away from B.

Next we moved work off the host. A peripheral could wait for a command on the pins. A result could become a byte of work for the next lane. That required a rule for a full queue, a stalled consumer and an interrupted transaction. The [job contract](lanes.md#job-timing) and [host recovery rules](host.md#services-and-faults) describe the limits.

## Replacing a live program

Atlas first used all 256 words of one bank for code. A second bank lets the host prepare an image while the other five engines keep running. It also gives us a way back if the comparison fails. Only the instructions roll back. A device may already have seen a pin change.

The last revision chose a deadline, three pin swaps, a readback check and a programmable polynomial. A fifth idea, recovering the sampling phase after each transition, fit in an ordinary [30-word program](verification.md#a-limit-worth-reproducing). That leaves the policy open to the next author.

## After the freeze

We kept the layout and instruction set fixed for the [new experiments](https://github.com/ianchan2/jane-street-asic/commit/990922f2c8c55087fa033d1c2566c990dd308257). Two failures changed our software. An extra MDIO wait moved a clock. Releasing SDA between an ACK and the next data bit briefly let a pull-up raise the wire. A final byte comparison would have missed the second mistake.

We then [added 26 separate examples](https://github.com/ianchan2/jane-street-asic/commit/0f86f30f660dc22b4d3410a33c667dfe5c8455b5) and rechecked every plotted sample. The last two exercises put a PS/2 host and a cassette block reader on the same frozen chip. The keyboard supplies an independent clock. The cassette supplies only transitions on one input.

## Reading the history

The [initial import](https://github.com/ianchan2/jane-street-asic/commit/c0373ac6e0dac6ee5a44a06baa678962faeb0e3f) through the [three-lane baseline](https://github.com/ianchan2/jane-street-asic/commit/cd003d643d3b905433118bbca186b3a3bc402413) are original commits. Later experiments were often saved as source bundles. Commits headed **Recover** reproduce the source files whose checksums matched those bundles. Their timestamps record recovery. Their parents show which designs to compare. The supporting tests in those snapshots are selected examples and can depend on old environments.

The [release freeze](https://github.com/ianchan2/jane-street-asic/commit/2e2ed01b07036b7ecd09a5cddeb319ee74e146c7) has an independent root. The recovered 6AD8 source tree matches it byte for byte. The subsequent [merge](https://github.com/ianchan2/jane-street-asic/commit/64f91d397aee138876bbd1d0a93f3a1cd12df20f) joins the histories while keeping the verified release files. To check that claim locally, run the following command in a clone with tags. It exits successfully with no output.

```sh
git diff --exit-code recovered-6ad8:src atlas-6ad8-freeze:src
```

## Design checkpoints

| Source | Change |
|---|---|
| [924f4c8](https://github.com/ianchan2/jane-street-asic/commit/924f4c87b061a6235489abe37caf48bb35b713fc) | FF04 · Connect the fourth lane and its UART output. |
| [c3c78dd](https://github.com/ianchan2/jane-street-asic/commit/c3c78dd3e18d10c23c40822216d596b26894d438) | FF06 · Add two engines and expand the serial link. |
| [344b196](https://github.com/ianchan2/jane-street-asic/commit/344b19607ecf3613db92659258a31a3d23c7c982) | FE06 · Pack six program banks into 176 words. |
| [64de0f0](https://github.com/ianchan2/jane-street-asic/commit/64de0f04ecc47eccdef123c6c6b8d0009e7617c6) | FE06 · Register the loader read row per bank. |
| [e51b3b7](https://github.com/ianchan2/jane-street-asic/commit/e51b3b7732df55f6b0d516c43f57c35f00686304) | 6E64 · Restore 64 words per lane with synchronous SRAM. |
| [6b31283](https://github.com/ianchan2/jane-street-asic/commit/6b312833c268d3ed0c092d03fb550255e6411e08) | 6E64 · Let A respond to a peer without host polling. |
| [24b855d](https://github.com/ianchan2/jane-street-asic/commit/24b855d17eadb51a4e3a07f1224ddb2303af25e9) | 6ED2 · Forward a register write from SPI to UART. |
| [5e51655](https://github.com/ianchan2/jane-street-asic/commit/5e51655823d9eb8735dadff360568117bc70d025) | 6ED5 · Switch C between interfaces and capture events. |
| [5d07f6b](https://github.com/ianchan2/jane-street-asic/commit/5d07f6bb994038bc6529ea9ea578e141e4535ef3) | 6ED5 · Shorten the register and boot comparison paths. |
| [4da14dc](https://github.com/ianchan2/jane-street-asic/commit/4da14dce23a3580716bc069fd49efaa4b86667a5) | 6AD6 R1 · Expand each lane to 256 words and add byte routes. |
| [bdd6be3](https://github.com/ianchan2/jane-street-asic/commit/bdd6be386ff647d19f5112aa6ef54f9f435cac39) | 6AD6 R2 · Guard the host POP and page controls. |
| [9983d68](https://github.com/ianchan2/jane-street-asic/commit/9983d6848412870210225476f782062a1e8b430c) | 6AD6 R3 · Preserve the second fault on a routed transfer. |
| [fc53800](https://github.com/ianchan2/jane-street-asic/commit/fc538007dad683b58ae5590b28205fbeb7660a22) | 6AD7 R4 · Add a spare image and per-lane state. |
| [b4a47f8](https://github.com/ianchan2/jane-street-asic/commit/b4a47f85de22431ce78cb1d23662dc5ce7330aad) | 6AD7 R4 · Latch queue intent before the close edge. |
| [ae307dd](https://github.com/ianchan2/jane-street-asic/commit/ae307ddaa05804c385302e95d0217094768c9458) | 6AD8 R5 · Integrate deadlines, cold pin maps and CRC checks. |

## Separate trials

These comparisons retain their own tags. The product does not inherit their configurations.

| Source | Question |
|---|---|
| [2a104ad](https://github.com/ianchan2/jane-street-asic/commit/2a104ad9d9ee092c585277867976b275f3132867) | Would the first configuration change close timing? It made setup worse. |
| [7af167a](https://github.com/ianchan2/jane-street-asic/commit/7af167a3bcce4c31d43838aec6f9a82b81f6a7db) | FF05 · Compare a fifth lane with full storage. |
| [9a0f322](https://github.com/ianchan2/jane-street-asic/commit/9a0f322e83b89d29a36932e09eba6142eb5bcc23) | FF04 · Move each loader read address next to its bank. |
| [575550e](https://github.com/ianchan2/jane-street-asic/commit/575550e2cb44a26d3a801ea1f6c7e147fc3cd1bd) | FE05 · Reduce two of the five program banks. |
| [2eb3996](https://github.com/ianchan2/jane-street-asic/commit/2eb39969dce536b63e121ecaa4169876313aefcf) | R5 study · Bound service time independently per lane. |
| [de1120a](https://github.com/ianchan2/jane-street-asic/commit/de1120abcb20d19340752717156bb38f17d903c8) | R5 study · Allow three independent cold pin swaps. |
| [8a56a4e](https://github.com/ianchan2/jane-street-asic/commit/8a56a4ef24eb19eef134dafb126ac015c6be72e8) | R5 study · Check the complete readback before acceptance. |
| [5976349](https://github.com/ianchan2/jane-street-asic/commit/59763494a31088ae4c1fa41a61601f2ff46f18d0) | R5 study · Allow a programmable CRC polynomial. |
