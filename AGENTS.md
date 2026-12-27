# How we review a change

Start at `GOAL.md` for the current milestone. Read the relevant rows of `docs/requirements.md`, the applicable decision and the test for the affected interface. Keep synthesizable logic in `src/`, tests and replay vectors in `test/`, and assembler and model code in `tools/` when implemented. Keep experiments off the production branch.

1. **Define the check first.** Give each task a base commit, owner, allowed paths, observable behavior and failure condition. For example, interrupt a load at every byte boundary and verify that all bidirectional output enables stay clear until a valid start.
2. **Separate the work.** Give competing designs identical stimuli and budgets in separate worktrees. Divide independent checks by interface. One integrator owns shared ports, encodings and merges. The project owner reviews the ISA, pin map, loader and critical cycle diagrams before RTL implementation.
3. **Run the user path.** For protocol changes, assemble source, load through the documented pins and compare external data, output enables and edge cycles against an independent model. Save a minimal failing vector and seed. Use assertions for reset, exclusive pin ownership and open-drain drive. Report proof assumptions and bounds.
4. **Make decisions reproducible.** Compare one change at a time with identical tool versions, PDK, constraints and seeds. Record the question, alternatives, measured result or estimate, evidence and reason to revisit in `docs/decisions/`. Keep synthesis estimates separate from routed timing.
5. **Review the actual revision.** A second reader tries to break the change. The integrator reruns the documented checks after integration. Hand off the branch and commit, command, versions, seed, outcome, blocked checks, AI contributions and next decision. Keep local commits small for human review. Publication and submission need separate approval.

## Why this workflow

These are project adaptations. No external framework is required.

- Lauren Tan's [Noodle](https://github.com/poteto/noodle) documents [worktree isolation and supervised review](https://poteto.github.io/noodle/getting-started). We use those boundaries with ordinary Git.
- The original [pstack](https://github.com/cursor/plugins/tree/main/pstack) is in Cursor's plugin repository. Its [design](https://github.com/cursor/plugins/blob/main/pstack/docs/guide/04-design.md), [verification](https://github.com/cursor/plugins/blob/main/pstack/docs/guide/06-verify-and-ship.md) and [handoff](https://github.com/cursor/plugins/blob/main/pstack/docs/guide/07-overnight.md) guides inform our experiments, checks and decision records.
- [ICM Architect](https://github.com/RinDig/icm-architect) suggests a fresh-reader test. A new contributor should find the next task and its check from the repository alone. Keep Tiny Tapeout's required paths intact.
- [MCPFS](https://github.com/openai/mcpfs) separates browsable references from executable tools. Use linked references and explicit local commands here. Its Linux demo can invoke remote actions even through a read-only mount.
