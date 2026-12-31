# How Atlas was developed

Ian chose the architecture goals, reviewed design tradeoffs and directed iteration. OpenAI Codex agents contributed research, design proposals, RTL, firmware, assembler and host code, test benches, formal checks, physical design scripts, result analysis, figures and prose. Separate agents wrote and reviewed checks. Their agreement alone cannot establish correctness.

The strongest evidence here is reproducible. A test supplies bytes and scheduled input transitions through the wrapper. A separate decoder reads the outputs. Deliberate errors check whether the decoder can detect the failures it is intended to catch. We report the checks that ran on this particular design separately from earlier experiments.

Python generates programs and checks pin captures. Icarus Verilog executes the wrapper and the functional gate model. [Physical implementation](physical.md) describes the tools and process used for layout and timing. [Verification](verification.md) identifies what the simulations leave open.

[The design history](history.md) distinguishes original commits, reconstructed checkpoints and abandoned experiments. The NOTICE file records the upstream template and the SRAM power-grid adaptations.

The organization of this guide owes a debt to the [Hardcaml starter project](https://github.com/janestreet/hardcaml_template_project) and [Jane Street's discussion of expect tests](https://blog.janestreet.com/the-joy-of-expect-tests/). A short experiment supplies the vocabulary for the rest of the guide. Each reference can also be read on its own.
