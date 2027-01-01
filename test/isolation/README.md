# Can updating one lane move another lane’s pins?

**No, under the conditions below.** The check pairs two copies of the wrapper. Either host may manage one chosen lane while the other five keep working. At each clock, all peers’ dedicated outputs, bidirectional data and output enables must match, even on released pads. The target can run different code. If it starts idle in both copies with equal pin registers, all 23 output bits except the serial reply match.

From the project root with Python 3.10+ and Yosys on PATH (tested with 0.72+120, `792a22c39`), run

```sh
python3 -IB test/isolation/run.py --all-lanes --logs /tmp/atlas-proof
```

Choose a fresh directory outside the checkout, or omit `--logs`. Omit `--all-lanes` for the original B scope. No PDK is needed.

The hosted ARM64 runner reached the original 55-second solver limit on lane C. Each SAT query now has 300 seconds and each Yosys process has 1,500 seconds for the group of queries. A timeout still fails the run. The assertions, assumptions, cover goals and negative controls are unchanged.

## Where the guarantee starts

- Match peer and configuration state in a live session, including unused queue storage. Pending peer events need an enabled source. Keep reset inactive and the chip selected. No route may enter or leave the target. The other five lanes can interact. Disable the A/B listener for A or B replacement. For C–F it can remain armed with equal bridge state.
- Match peer inputs and sampled histories. Serial UI0–2 and the target inputs may differ. Connecting a target output back into a peer input can violate this condition. The [wrapper](../../src/project.v) applies the cold map to pads before sampling and after drive selection. The proof leaves all eight maps free.

| Target | Private UI | Private UO | Private UIO on map 0 | Peer bits checked |
|---|---|---|---|---:|
| A | 3–4 | 1–3 | 0 | 18 |
| B | 5 | 4 | 4 | 20 |
| C | 7 | 6 | 6–7 | 18 |
| D | 6 | 7 | 2 | 20 |
| E | — | 5 | 1 | 20 |
| F | — | — | 3, 5 | 19 |

- Either host can stay quiet or send target pause, resume, replacement, rollback, retirement, query or cache read. Start with a consistent parser as defined by [`valid`](property.svh). Restrictions apply to the **received** lane and header on synchronized strobes 4 and 18. Bank data, complements and tags may differ or be wrong.
- Each peer SRAM starts equal across copies, including pending reads. Assume deterministic identical read and hold behavior. The proof shares an arbitrary read word per peer, checks equal addresses and enables and rules out writes. BIST is tied off. Target and trace reads vary independently.
- The stronger idle case requires empty target queues, no busy, stop or waiting flag and service mode zero.

## What the solver checks

[The driver](run.py) hashes the RTL, flattens the wrapper and exposes all 3,462 flop bits and seven memory interfaces. It ties shared current state across two copies and checks **next** state. Three proofs per target cover pending-event preservation, peer isolation and management, and the idle case. These one-edge implications repeat for any number of clocks from a related binary state. They do not establish convergence from cold boot, progress, CRC accumulation, macro internals, trace or host equality, or timing between clocks.

The checks also predict marker entry or refusal, tag acceptance, inactive half selection, close ACK and bank changes. Each target has nine single-edge witnesses across all eight maps. They exercise marker entry, a write while a peer drives, good and bad tags, installation while a peer launches, rollback, mismatch rejection, retirement and installation with all five peers busy. For C–F the busy installation witness also requires the A/B listener armed. These are local decisions. They do not prove each history reachable from reset.

Six [RTL edits](mutants.py) applied to both copies during B management must expose a disabled replacement marker, an extra C bank flip, rollback targeting A, an A memory write, lost A drive and a missed A launch. The drive fault must also be caught on A’s UIO4 during an F write on map 7.

## A reachable check

With the [switch](../../examples/extensions/switch/README.md) models and Icarus installed, set `KIT` to the matching IHP `libs.ref` and use a new output directory.

```sh
python3 -IB test/isolation/fork.py /tmp/atlas-forks --kit "$KIT" --bin "$(dirname "$(command -v iverilog)")"
```

The fresh 568,544-clock RTL run matched the stored RTL and functional gates. Three new RTL controls each repeat the same cold prefix, then suppress one reject, install or rollback frame. All 23 non-host bits matched for 32,928 clocks each. UO0 differed on 17,686, 17,675 and 67 samples respectively.

Flip two bits in pause `09A03` to form `01803`. Both commands pass parity and get acknowledged. A’s UO1 first differs at tick 241,957 because the second command pauses A.
