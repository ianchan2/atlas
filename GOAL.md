# A new protocol on unchanged hardware

Build an original, general-purpose emulator that a new programmer can extend after fabrication. Aim for a tapeout by showing the evidence clearly. [Jane Street](https://blog.janestreet.com/protocol-emulator-asic-competition/) prioritizes flexibility, followed by useful demonstrations, original architecture, verification and readable explanations. There is no published score formula.

**Deadline** is 18 January 2027 at 23:59 AoE, or 19 January at 05:59 Chicago time. Target a release candidate by 16 January CT. Leave time for the public release review and submission form. These dates below are internal planning targets.

| Stage | Target CT | Evidence needed to advance |
|---|---|---|
| M0 · Bring-up | Dec 26 | Local stock and differential checks, lint, formal, metadata, a fault they catch and an architecture comparison. Local checks passed. [Physical checks remain open](docs/verification.md). |
| M1 · Programmer contract | Dec 30 | Review the [pin, load and timing assumptions](docs/decisions/002-review.md). Hand-schedule all three workloads. Specify opcode effects, reset and errors. Build a small assembler, readback tool and independent cycle model. Obtain human review of ISA, pins and FSM timing **before engine RTL**. |
| M2 · Baseline programs | Jan 5 | Through the real loader, demonstrate UART, all four SPI modes and 100/400 kHz I²C on the same design. Independent peer traces match the model and RTL for valid and malformed inputs. Capture early mapped area and start hardening as soon as a runner is available. |
| M3 · Blind extension | Jan 9 | Freeze the implementation, host tools and guide. Independent author chooses an unplanned benign protocol. Save bytes, predictions, peer tests and traces. Run a simultaneous pair and measure any changes in edge timing. Reject RTL edits as proof of that freeze. |
| M4 · Physical closure | Jan 14 | Official GDS and precheck on the exact candidate. Review routed timing, pin safety, area, LVS and power connectivity. Replay baseline and blind challenge on the same netlist. If a functional change breaks the freeze, repeat M3. |
| M5 · Release | Jan 16 | Fresh checkout replay, examples and clear guide. Report successes, failures, limitations and AI use. Inspect licenses and history. Owner reviews the small commits, public release and submission separately. Confirm the form and submit only with approval. |

**Current decision** is whether to test two private 32-word lanes against a fixed-slot alternative with the proposed three-input, one-output loader. No ISA or implementation is approved. The integrator owns the branch. Keep any alternate engines isolated until identical tests and area evidence support a choice. Secure an approved physical runner in parallel with M1. Cut speculative protocols first if timing slips.

Use the [requirements and evidence checklist](docs/requirements.md) for release. Never spend credits, publish the repository, invite others or submit on the strength of a test result alone.
