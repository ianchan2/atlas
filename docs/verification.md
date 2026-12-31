# What appears on the pins?

We check the wrapper where a peripheral would see it. Each test supplies a reset, a serial program load, host commands and external inputs. At each falling edge the bench saves three bytes in order. They are the dedicated outputs, the bidirectional output enables and the bidirectional output data.

The enables matter. A controller that drives high when it should let go can return the right byte while holding another device off the bus.

## A comparison, then a counterexample

In [the change to F](inspect.html), the quiet run and the update run match on all 23 nonserial bits for 41,000 consecutive clocks. There are two ways this test could be too easy. The other lanes might ignore their inputs, or the replacement might never take effect.

- Delay the five inputs by 17, 19, 21, 23 and 25 clocks. The five corresponding output edges move by exactly those amounts.
- Give F the same input before and after replacement. Both its returned byte and the bit stream on UIO5 change from `96` to `69`.

Run `python3 -IB replay.py --details` to find the first failing sample for each intentional error. The checker rejects a displaced edge, unrelated pin drift, an incorrect F bit, a changed memory echo and a missing acknowledgement. These mutations change the saved observation in memory. They test the checker.

## What survives a reset?

[The first program](../examples/cold-0.asm) sends `96` and saves it in private byte 3. Deselect the chip. The host tries a command from the old session. After reset, it tries to load a complete image but stops one bit before the end of the tag. Both transactions close without acknowledgement. Neither starts a job.

The host resets and loads [a different program](../examples/cold-1.asm). For this test we chose a mask after layout by taking the first byte of the netlist digest and setting its high bit. The job XORs the same input with private byte 3 and this mask, `F6`. If the old state leaked through, the result would equal the mask. We get `60`. We also change the bit width from 4 clocks to 6. The program runs only after an explicit step.

Use `python3 -IB check_cold.py` to repeat the checks over 593,676 samples. The [test](../test/cold.py) observes the boot echoes and external pins on every clock. It models logical deselection and reset. No supply voltage is switched in the simulator.

## The regression set

The [capture index](../evidence/regression.json) records input and output digests per test. A gate match means exact equality over the entire capture with a functional netlist. No cell or wire delay is applied in this simulation.

| Test | Clocks | RTL and gates | Distinguishing check |
|---|---:|---|---|
| system | 434,728 | Match | Six independent counters, retained state across replacement and rollback, local purge and reset. |
| deadline | 253,048 | Match | An eight-clock store succeeds, a nine-clock store fails. Polling and held outputs also expire. |
| edges | 209,685 | Match | Receive six Manchester frames, record edges and exercise two fault exits. |
| pins | 1,796,676 | Match | Check eight legal maps and reject an invalid map with an otherwise valid checksum. |
| peers | 325,966 | Match | Replace F under five independently timed inputs. |
| service | 212,670 | Match | Trigger work, transfer results and stall one of three paths. |
| replace | 1,718,818 | Match | Distinguish refusal, acceptance and a bad echo after a successful close. |
| crc | 204,360 | Match | Compare fixed and programmable polynomials, including widths 8, 12 and 16. |

These eight core tests account for 5,155,951 clock samples. The five [serial port tests](peripherals.md) bring the total to 6,243,803 samples across 13 tests. One long test can repeat many states. The number measures the length of this workload, without implying exhaustive coverage.

## After the hardware freeze

The [20 additional experiments](protocols.md) use the same frozen wrapper and routed netlist. The [iBus](challenge.md) and [FSI](../examples/extensions/fsi/README.md) programmers made predictions before their first wrapper runs. The [retry ledger](../examples/extensions/ledger/README.md) adds a check on what happens after a silent rejection. A later success could hide a premature write, so the peer immediately requests the previous receipt. Each replay regenerates the complete host stimulus, checks both capture hashes and runs its pin decoder.

For one boundary, try `python3 -IB examples/extensions/run.py stress`. At tick 457,657 a timeout releases the I²C wire as the UART starts a reply. The [seeded schedule](../examples/extensions/stress/README.md) checks 23 bus windows and 29 UART attempts. An independent challenge to the USB checker exposed a blind spot. The decoder accepted a flipped leading zero at tick 197,118 because the host parser consumes only the last 15 bits. The [runner](../examples/extensions/run.py) now checks all three prefix bits on ordinary frames.

Run `python3 -IB ci/verify.py --replay` in a clean checkout. It checks the file inventory, local references and the saved experiments. The checks do not require a PDK. For one new simulation see [the runner](../examples/extensions/README.md). For the whole set see below.

## Try to break an invariant

Run `python3 -IB test/formal/run.py` with Yosys and `python3 -IB test/mutation/run.py` with Icarus Verilog. Neither uses the PDK. The [unit results](../evidence/units.txt) list the outcomes for those two suites and the values observed on each edited copy.

- [Module safety](../test/formal/README.md) covers the bridge, queue, loader and execution engine. Eight induction checks passed, 14 witnesses reached their targets and a deliberately broken refill yielded a counterexample. Some short witnesses start from explicitly assumed states. The proofs cover local safety, with stated assumptions on the interfaces. Whole-chip progress remains outside their scope.
- [Two copies of the wrapper](../test/isolation/README.md) agree on five neighbors’ outputs and enables throughout B-only management under explicit wiring, state and SRAM assumptions. Five deliberate RTL faults break this guarantee. A parity-preserving change that addresses A shows why the received command matters.
- [Directed mutations](../test/mutation/README.md) change one RTL operator at a time. The four pristine benches passed 166 checks. All 13 selected edits failed at the intended assertion. No compile or runtime failure earned credit. This tests specific contracts, without estimating overall mutation coverage.

## Between samples

We repeated the six-lane experiment, a live EEPROM read, a UART to Joybus change and a fault recovery test with [routed delays](../timed/README.md). All 1,661,294 falling samples matched the functional captures. Late sampling exposed five reply clears, one at each reset with deselection. Each occurred 2,433 ps after the falling edge. The first two exposed an incorrect assumption in our checker. We predicted the remaining three before starting the new simulations. Rejecting, installing and rolling back B each matched a quiet comparison over 32,928 clocks, including 218 transitions with no change in modeled delay.

Run `python3 -IB timed/extend.py both --saved` for the switch and recovery, and `python3 -IB timed/pairs.py` for the earlier mixed experiment. These checks inspect recorded transitions and regenerate expected samples. The model uses typical interconnect and cell delays. Inertial filtering can suppress narrow pulses. Use [static timing](physical.md) for setup and hold.

## Count each capture once

| Workload | Paired clock samples | How to repeat it |
|---|---:|---|
| 13 core and port tests | 6,243,803 | `ci/pins.py` |
| Cold reload | 593,676 | `ci/pins.py` |
| 20 additional programs | 11,201,434 | `ci/pins.py` |
| Original catalogue | 38,397,748 | `simulate.py catalogue` |
| Supplement | 6,001,515 | `simulate.py packets` |
| Set 3 | 7,301,036 | `simulate.py collection` |
| Set 4 | 4,594,523 | `simulate.py set4` |
| Total | **74,333,735** | One count per matched pair |

The response on F is already in the core tests. The table omits interpreter sweeps, deliberate corruptions of saved traces, earlier versions and repeated runs. A million clocks spent waiting for a slow input say little about the number of states covered. The fault examples show what each test can distinguish.

The offline workflow checks stored observations and file digests without recompiling hardware. Of these clocks, 69,503,750 have saved pin streams. For seven of the core tests we ship inputs and digests instead. With the kit below, the [pin runner](../ci/pins.py) rebuilds the RTL and gate simulations of the first three rows and checks every trace against its original digest. Use `--list` to see the 34 cases without running them.

## A limit worth reproducing

The [Manchester receiver](../examples/receiver.asm) assumes a 24-clock symbol. It samples the first half 18 clocks after the last centre and waits for the next centre transition. An adjacent STAMP records the observed time. Each symbol supplies a fresh phase reference.

Run `python3 -IB test/phase.py` to reproduce the [timing sweep](../test/phase.py). The instruction model tries all 256 bytes, symbol periods of 23 to 25 clocks in half-clock steps, eight initial phases and five deterministic jitter patterns. Resynchronizing at the center decoded all 51,200 cases. Sampling at a fixed cadence after the same initial sync gave 16,576 payload errors. The sweep is larger than the pin test. It assumes ordered edges, a known symbol rate and bounded jitter. At a period of 20, one clean input byte `07` decoded as `06` with no fault. Check frame integrity separately.

## Run the simulator

Use Python 3.10 or newer and Icarus Verilog. Set `KIT` to `$PDK_ROOT/ihp-sg13cmos5l/libs.ref`. The tested IHP PDK revision is `e73adb4045731ddec21634146d536380057f6a26`. Each run takes a fresh output directory. The [input manifest](../evidence/design.json) lists the exact RTL, kit models and functional netlist expected by the runner.

```sh
python3 -IB ci/pins.py --kit "$KIT" --out /tmp/atlas-pins --jobs 4
python3 -IB simulate.py cold /tmp/atlas-cold --kit "$KIT"
python3 -IB simulate.py peers /tmp/atlas-peers --kit "$KIT" --model both
python3 -IB simulate.py catalogue /tmp/atlas-token --kit "$KIT" --cards usb
python3 -IB simulate.py packets /tmp/atlas-packets --kit "$KIT" --model both
python3 -IB simulate.py collection /tmp/atlas-set3 --kit "$KIT" --model both
python3 -IB simulate.py set4 /tmp/atlas-set4 --kit "$KIT" --model both
python3 -IB simulate.py suite /tmp/atlas-deadline --kit "$KIT" --case deadline
```

Use `--bin` to specify the directory containing iverilog and vvp. Use `--model rtl` for RTL alone. Omit `--cards` for all 246 original examples. The `packets` command covers the next 26 entries. Use `collection` for Set 3 and `set4` for Set 4. The result directory holds the stimulus, expected outputs or decoded observations and per-model hashes. The suite compares a fresh run against the matching frozen output digest.

For [Set 3](../examples/collection/README.md), `python3 -IB collection.py build /tmp/atlas-inputs` writes the assembly listings and complete stimulus without a PDK. The simulator builds the same stream internally. Supply `--lock /tmp/atlas-inputs/lock.json` to check the stimuli, assembly listings and programs before simulation. The [receipt](../evidence/collection/receipt.json) binds both captures to the source modules, design manifest and input bytes. `python3 -IB collection.py verify` replays the shared capture and checks the report, example counts and every plotted pin against the saved samples and applied inputs.

[What ran in the catalogue](catalogue.md) · [Physical timing](physical.md) · [Development method](method.md)
