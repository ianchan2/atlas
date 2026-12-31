# Can a B update move another lane’s pins?

**No, within the contract below.** On each clock the two copies agree on UO1–3, UO5–7 and the seven non-B pads’ data and enables. That covers 20 bits, including data on released pins, across all eight pin maps. B itself can run different code. If B starts idle in both copies with equal pin registers, all 23 bits except the serial reply agree.

From the project root with Python 3.10+ and Yosys on PATH (tested with 0.72+120, `792a22c39`), run

```sh
python3 -IB test/isolation/run.py --logs /tmp/atlas-proof
```

Choose a fresh directory outside the checkout, or omit `--logs`. No PDK is needed.

## Where the guarantee starts

- Start with equal peer and configuration state in a live session, including unused queue storage. A pending peer event must have an enabled source. Keep reset inactive and the chip selected. Disable the A/B listener. No route may enter or leave B. The other five lanes can interact.
- Match external inputs and their sampled histories except UI0–2, UI5 and B’s mapped UIO4 or UIO0. Wiring B back into another input can violate this condition.
- Either host can stay quiet or send the [listed frames](property.svh) for B pause, resume, replacement, rollback, retirement, query or cache read. Restrictions apply to the **received** lane and header on synchronized strobes 4 and 18. Start with a consistent parser as defined by `valid`. Payloads, complements and tags can differ or be wrong.
- Each peer SRAM starts equal across copies, including pending reads. Assume deterministic identical read and hold behavior. The proof shares an arbitrary read word per peer, checks equal addresses and enables and rules out writes. BIST is tied off. B and trace reads vary independently.
- For the stronger idle case, B has empty queues, no busy, stop or waiting flag and service mode zero.

## What passed

[The driver](run.py) checks the RTL hashes, flattens the actual wrapper, then exposes all 3,462 flop bits and seven memory interfaces. It ties 2,642 current state bits across two copies and proves equality of their **next** values. Three SAT checks passed. Pending peer events retain a source. Every allowed edge preserves the relation and agrees on peer pins. Idle B also stays idle with matching pins. Repeating the step gives safety for any length. This assumes a related binary starting state. It does not establish convergence from cold boot, progress, tag arithmetic, macro internals, trace or host equality, or timing between clocks.

The checks also predict B’s final tag decision, inactive half selection, close acknowledgement and bank changes on install, rollback or retirement. Six single-edge witnesses exercise a B write while A drives, good and bad tags, installation while A launches, rollback and mismatch rejection. They illustrate local decisions without proving full histories. Five [RTL edits](mutants.py), each applied to both copies, exposed an extra C bank flip, a rollback targeting A, an A memory write, lost A drive and a missed A launch.

## A reachable check

With the [switch](../../examples/extensions/switch/README.md) models and Icarus installed, set `KIT` to the matching IHP `libs.ref` and use a new output directory.

```sh
python3 -IB test/isolation/fork.py /tmp/atlas-forks --kit "$KIT" --bin "$(dirname "$(command -v iverilog)")"
```

The fresh 568,544-clock RTL run matched the stored RTL and functional gates. Three new RTL controls each repeat the same cold prefix, then suppress one reject, install or rollback frame. All 23 non-host bits matched for 32,928 clocks each. UO0 differed on 17,686, 17,675 and 67 samples respectively.

Flip two bits in pause `09A03` to form `01803`. Both commands pass parity and get acknowledged. A’s UO1 first differs at tick 241,957 because the second command pauses A.
