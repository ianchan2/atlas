# Baseline verification

Run from the repository root with the [pinned tools](../docs/verification.md). The root Makefile forces a rebuild and checks XML for failures and missing or skipped baseline cases. The Tiny Tapeout gate action enters this directory directly and runs both test modules with its own XML checker.

| Command | Scope |
|---|---|
| `make stock` | Original example in `test.py`, 20 + 30 = 50 after the reset stimulus. |
| `make test` | Stock plus `compare.py`. Compare the three output buses against `tools/model.py` for the CSV and seeded input pairs. |
| `make formal` | Three combinational properties, including bidirectional output enables held low. |
| `make lint` | Verilator with all warnings enabled except the template filename convention. |
| `make gate` | Same tests on the fresh unpowered IHP netlist with PDK cell models. Requires a local GDS build and `PDK_ROOT`. |

Use `make test COCOTB_RANDOM_SEED=20270118` to replay the default. Inspect `test/results.xml` and `test/tb.fst` before rerunning. View with `cd test && gtkwave tb.fst tb.gtkw`. Reduce any mismatch to inputs, expected and observed buses, revision, seed and command. Preserve that vector in the source tree.

Replace all adder-specific checks when the reviewed programmable design lands. Test through the external host interface and use independent protocol monitors. Never initialize production state by forcing internal registers.
