# Verification record

## Routed A636 at a840e4b

[Three timing trials and limitations](decisions/005-physical.md) document the extracted results and local checks. Reproduce the address invariant and negative control with [the proof script](../test/address/replay.sh).

## A636 programmable delay

The [new instruction](decisions/004-programmed-delay.md) adds independent delay selection. Replayed the A626 baseline from `ca6556a` before changing RTL. With identical flattened mapping, ties, library and LEF site accounting, A636 uses 209,722 sites (31.495%) versus 206,315 (30.984%). The increase is 3,407 sites, 6,181.6608 µm² or 1.65%. There are 4,064 flip-flops, 30 more. ABC also changed the mix of gates in unrelated logic. This whole-map delta exceeds the 0.8% estimate from a different draft. No conclusion about placement or clock closure follows.

At seed 20270118 all nine RTL tests and the 24-schedule sweep passed. The engine unit test ran 283,130 ticks, exercised all 512 delay lengths and checked sampling, hold and watchdog precedence. Both engine and queue proofs and all seven witnesses passed. Only C0D0 changed legality, bringing the total to 27,114. The 5 toolchain and 12 host tests include all 1,536 settings across three lanes, single-bit command corruption and refusal of unsafe work. The planner rejects 14 of 4,096 setting/length combinations. Raw wire tests exercise both sides of that deadline.

After one-cycle pulses on ui3, ui5 and ui7 together, uio_oe reached 0x51 three clocks later. The lines then released independently at offsets 5, 130 and 516. The same test staggered the triggers, dropped one receipt and injected a two-bit command change that passed parity but failed echo verification. These are digital observations. The protected host requires independent evidence of session continuity.

All nine pin cases passed on the same A636 pre-layout map in Verilator. The seven original cases ran together and the two additional cases ran separately. The image-aware recovery test also passed on replay. These results exclude routed interconnect.

## Historical M2 baseline at ca6556a

Local Mac ARM64, seed 20270118, three 64×16 lanes, A626 profile. [Test index](../test/README.md) · [RTL](../src/project.v) · [Programs](programming.md) · [Host](host.md).

| Check | Observation and scope |
|---|---|
| TT metadata, Verilator lint and generic Yosys synthesis | Passed locally. 8×4 tiles, 60 MHz metadata and a 16.666 ns target. No routed timing result. |
| ISA and host tools | Four assembler tests and six host tests. All 65,536 words compared against RTL encoding legality. 27,113 pass before runtime or lane restrictions. All 24,672 single-bit mutations of canonical commands were rejected by the codec. |
| Engine, link and queue unit tests | Engine ran 82,154 clocks. Checked malformed boot, delayed responses, queue wrap, staged visibility, concurrent grants, faults and reset. |
| Seven required RTL pin tests | Passed, including a full serial boot with verified readback. `make stock` runs the first of these again. No internal state is forced. |
| RTL concurrency sweep | One boot, six payload patterns, two SPI speeds, host spacing of 180 or 230 ticks and 0–3 extra ticks on the first I²C ACK. All 240 replies matched in order. Three active intervals overlapped by 2,709–2,762 clocks. |
| Engine safety | Z3 k-induction, depth 8, lane C mask. Assume first-edge clear. Instructions, pin samples and queue inputs can subsequently vary freely. Proves event exclusivity, reset and parking, no unowned outputs, open-drain data low and stable data on rising enables. Covers reached at steps 4, 5 and 6. |
| Queue safety | Z3 k-induction, depth 8. Assumes initially clear, stable legal job size, proper engine reservation and single-host grant discipline. Proves capacity and pointer relationships, staged invisibility and fault stop. Depth-22 covers reached fault with a granted push at step 8 and full RX with queued input at step 16. Neither proof establishes end-to-end correctness. |

### Timing and failure examples

- The [concurrent run](../test/test.py) starts UART, I²C and SPI at ticks 1,429, 1,609 and 1,789 from the first resident select. HALT occurs at 6,659, 4,639 and 5,682. The receiver samples every SPI bit even while the other two lanes are active. The 29-word A program switches speed between jobs without reloading.
- SPI controller modes 0–3 each use one program supporting two rates. For modes 2 and 3, SCK parks low 12 ticks after deselection. UART TX uses 521 ticks per bit. Separately armed UART RX works with the 115,200 and 9,600 baud fixtures. The slowest late-start example halts at tick 65,520, only 16 ticks before the watchdog. Continuous UART reception remains open.
- The [readback regression](../test/feedback.py) corrects an early model that made a registered U change visible one clock too soon. A three-tick hold produces fault 2. A four-tick hold succeeds. The concurrent I²C bit period is 151 clocks or 397.351 kHz at the target. The two guarded programs give 99.834 and 375.000 kHz. Standard mode returns 1 for either NACK. Only ideal digital feedback was used here.
- Timing at real voltage thresholds remains open. An illustrative 180 ns SCL fall and 20 ns SDA fall measured from 70% to 30% on linear ramps can defeat the 15-tick data delay. SCL reaches 30% after 315 ns while SDA crosses 70% at 250 + 15 = 265 ns. That leaves a 50 ns hold deficit. The 24-tick Fast delay avoids this example. Measure board pull-ups, slopes, setup, sample uncertainty and release before any bus claim.
- A late illegal word after NEXT yields one fault without leaking staged data. A stalled SCL may leave the external transfer incomplete. Even parity catches a single bit. Two changed command bits can turn 0x55 into 0x56 and still pass. The [lost receipt test](../test/receipts.py) recovers an admitted push in a known live session. Reset destroys that evidence. Treat a lost session as unknown.

### CMOS5L area and functional mapping

Use the CMOS5L typical 1.20 V, 25 °C Liberty and matching standard-cell LEF from PDK revision `e73adb4045731ddec21634146d536380057f6a26`. The local files have SHA-256 hashes `34163f3e7de9f854afac57332ba06f1739b78e7ac35660a8a5ddd39c570124ad` and `c47c436758ae87288324aa1f5a84fcc8faf813bf19df1a400b32258fff4e1219` respectively. The mapped simulation also needs a working C++ compiler.

```sh
make area LIBERTY="$LIBERTY"
python3 -B tools/area.py "$LEF" "${TT_DIR:-tt}/tech/ihp-sg13cmos5l/def/tt_block_8x4_pgvdd.def"
make mapped-test LIBERTY="$LIBERTY"
```

The flattened Yosys/ABC map contains 20,163 cells including 4,034 flip-flops, 4,034 high ties and 61 low ties. Liberty totals 374,330.7162 µm². LEF counts 206,315 of 665,880 gross sites, or 374,337.9360 µm² and 30.984%. Our early screen assumes 90% usable with 50% of that available to these cells. This leaves 93,331 sites to the assumed cap. Real row cuts, placement, buffers, clock tree, fanout repair, routing, setup and hold remain unmeasured.

All seven required pin tests passed on the same mapped netlist in Verilator, six in one run and the lost-receipt case separately. The next `make mapped-test` run groups all seven. An earlier Icarus mapped run passed the concurrent smoke and was stopped for runtime during the second case. Its interrupted XML is excluded. The 24-schedule sweep ran on RTL only.

The mapped test uses Verilator and Liberty-derived digital cell functions. It is two-state and zero-delay. The official flow, its PDK models and four-state gate replay remain separate requirements.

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

The owner selected three lanes and approved starting RTL after architecture review. AI agents authored the RTL, assembler, host reference, tests, proofs, analysis and documentation. Separate workers checked pin traces and found the self-read discrepancy. The integrator added the regression and reran the combined checks. The team also traced setup failures, checked address equivalence, prepared the local TT flow and compared independent reports to the packaged bytes. Human review, resolution of electrical warnings, a blind protocol challenge and authorization to publish or submit remain outstanding.

The [template](https://github.com/TinyTapeout/ttihp-verilog-template/tree/3b87b05b738e62103995470f655c4d218d6407fb) adder, its original verification report and a deliberately injected enable failure are preserved in the project at commit `d527d66`. They are excluded from M2 evidence.
