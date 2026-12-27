# What has been checked

M0 checks the **template adder only**. This records the local Mac ARM64 run on 26 December 2026 CT. No prior cloud result is counted. The actual pin implementation is in [project.v](../src/project.v).

| Check | Result and limit |
|---|---|
| Unedited upstream snapshot | Git tree `71c2ca7d9309b921cad49cdffcd686d0f928d765`. In `test/`, `make -B` and `python -m cocotb_tools.check_results results.xml` passed 1/1. |
| Configured 8×4 checkout | `make docs` passed Tiny Tapeout's metadata and datasheet content checker. No PDF build. |
| `make stock` and `make test` | 1/1 and 2/2 respectively. The second run includes the same stock test. Seed 20270118. The added comparison checked 7 fixed + 256 seeded byte pairs on all three output buses. |
| `make lint` and `make formal` | Verilator passed. SymbiYosys with Z3 passed base case and induction, depth 1. No input assumptions. Sum modulo 256, zero bidirectional data and zero enables for every binary combination. No sequential or metastability claim. |
| Deliberate fault in an isolated copy | Replacing `assign uio_oe = 0;` with `assign uio_oe = 8'h01;` escaped stock. The pin comparison failed at (0, 0), observing (0, 0, 1) instead of zeros. Formal failed on the enable assertion at step 0. The control copy passed all three. |
| Empty test selection | `make test COCOTB_TEST_FILTER=does_not_exist` failed as intended. XML with zero failures can still omit required tests. |
| `make sweep` | Reproduces the [abstract timing comparison](decisions/001-engines.md). No emulator RTL is involved. |
| Physical and hosted checks | `make physical-check` stopped on missing Docker. GDS, precheck, gate simulation, STA, FPGA build and hosted Actions have no result here. |

## Reproduce the local checks

Use GNU Make and Python 3.11.15 with a fresh virtual environment. On an Apple Silicon Mac the tested build is [OSS CAD Suite 2026-12-26](https://github.com/YosysHQ/oss-cad-suite-build/releases/tag/2026-12-26). Place the official archive outside the worktree. The following assumes that its extracted directory is a sibling of the repository.

```sh
(cd .. && echo 'c7142463480056f315233a28c5f5235e11fc1456a0cc3ce88e26b79aec52aa3e  oss-cad-suite-darwin-arm64-20261226.tgz' | shasum -a 256 -c - && tar -xzf oss-cad-suite-darwin-arm64-20261226.tgz)
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r test/requirements.txt PyYAML==6.0.3
export OSS_CAD_HOME="$(cd ../oss-cad-suite && pwd)"
make stock
make check
git clone https://github.com/TinyTapeout/tt-support-tools.git tt
git -C tt checkout --detach 18d837117bb87eb958fb0bd8702b498aed1652f7
make docs
```

The first Mac run failed because the suite's `bin/vvp` overwrote the virtual environment and mixed cocotb entry points. On Darwin the root Makefile uses the suite's `libexec` Icarus pair when `OSS_CAD_HOME` is set. Keep the virtual environment first on PATH. The embedding log reports Python 3.11.9, while the invoked interpreter reports 3.11.15. Verify the log shows cocotb **2.1.0**. Other platforms can use their native tools on PATH with that variable unset.

| Tool | Local version |
|---|---|
| Icarus + vvp | 14.0 development build, 2ddf78877 |
| Verilator | 5.055 development build, fd909f1ff |
| Yosys / SBY / Z3 | 0.72+120 (792a22c39) / 0.72 / 4.15.5 |
| Python test dependencies | cocotb 2.1.0, pytest 8.4.2 as supplied by Tiny Tapeout |

## Physical verification path

The four workflows are manual. The template's Pages viewer is omitted. Only run approved, included minutes. The [shuttle action](https://github.com/TinyTapeout/tt-gds-action/tree/cb8b42247b1281559588339aa31dc0229e10a273) is pinned at the peeled ttihp27a commit. Direct action references and supported `tools-ref` inputs are pinned. Nested actions and runner images remain upstream dependencies. The Linux RTL test uses Tiny Tapeout Icarus 13.0, matching the hosted gate action. Confirm the organizer's current versions again before release.

On an authorized host with Docker running, follow the [local guide](https://tinytapeout.com/guides/local-hardening/) using the pinned support checkout above and a **separate** Python 3.11 environment for hardening. Run these commands from the project root.

```sh
export PDK=ihp-sg13cmos5l PDK_ROOT="$PWD/pdk" LIBRELANE_TAG=3.1.0
python -m pip install -r tt/requirements.txt librelane==3.1.0
make physical-check
./tt/tt_tool.py --pdk "$PDK" --create-user-config
./tt/tt_tool.py --pdk "$PDK" --harden
./tt/tt_tool.py --pdk "$PDK" --print-warnings
```

Return to the simulation environment in the same shell for `make gate`. Match the generated PDK revision to [precheck](https://github.com/TinyTapeout/tt-gds-action/blob/cb8b42247b1281559588339aa31dc0229e10a273/precheck/action.yml) (`e73adb4045731ddec21634146d536380057f6a26`). For a hosted run inspect **gds**, **precheck** and **gl_test** individually at the same commit. Save run URL, head SHA, version report, layout, utilization, timing corners, DRC/LVS, precheck log and gate XML. Replaying the functional netlist alone cannot establish physical timing.

## AI and review record

AI agents researched primary sources, prepared the build wrapper, tests, assertions, timing experiment and documentation. A separate agent reran the control and injected the enable fault. The adder and original test are upstream examples. Human architecture and implementation review are pending. At each milestone record generated work, independent checks, issues, human sign-off and remaining gaps here.
