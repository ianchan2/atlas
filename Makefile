# Run from the project root. No target starts a cloud job or installs packages.
export COCOTB_RANDOM_SEED ?= 20270118
PYTHON ?= python3
PDK := ihp-sg13cmos5l
TOP := tt_um_ianchan2_proto
RTL := src/project.v src/word_legal.v src/engine.v src/queue.v src/link.v

# The Darwin suite's bin/vvp launcher overwrites the virtualenv's Python.
# Use the underlying pair only when an explicit suite directory is supplied.
ifdef OSS_CAD_HOME
CAD_BIN := $(OSS_CAD_HOME)/bin/
export PATH := $(PATH):$(OSS_CAD_HOME)/bin
ifeq ($(shell uname -s),Darwin)
export ICARUS_BIN_DIR := $(OSS_CAD_HOME)/libexec
endif
endif

.PHONY: check stock test concurrency lint formal unit toolchain synth area mapped-test sweep docs gate physical-check
check: lint unit toolchain formal test concurrency synth

stock:
	cd test && $(MAKE) -B COCOTB_TEST_MODULES=test
	$(PYTHON) test/check_run.py $@

test:
	cd test && $(MAKE) -B
	$(PYTHON) test/check_run.py $@

concurrency:
	cd test && $(MAKE) -B SIM_BUILD=sim_build/multi COCOTB_RESULTS_FILE=sim_build/multi/results.xml COCOTB_TEST_MODULES=concurrency FST=-none
	$(PYTHON) test/check_run.py $@ test/sim_build/multi/results.xml

lint:
	$(CAD_BIN)verilator --lint-only -Wall -Wno-DECLFILENAME --top-module $(TOP) $(RTL)

unit:
	mkdir -p build
	$(PYTHON) -B test/legality.py
	@set -e; for name in engine_tb link_tb queue_tb decode_tb; do \
		$(CAD_BIN)iverilog -g2012 -s $$name -o build/$$name $(RTL) test/$$name.sv; \
		$(CAD_BIN)vvp build/$$name; done

toolchain:
	$(PYTHON) -B test/toolchain_test.py
	$(PYTHON) -B test/host_test.py

formal:
	mkdir -p build
	$(CAD_BIN)sby -f -d build/engine_prove test/engine.sby prove
	$(CAD_BIN)sby -f -d build/engine_cover test/engine.sby cover
	$(CAD_BIN)sby -f -d build/queue_prove test/queue.sby prove
	$(CAD_BIN)sby -f -d build/queue_cover test/queue.sby cover

synth:
	mkdir -p build
	$(CAD_BIN)yosys -q -l build/synth.log -p 'read_verilog $(RTL); synth -top $(TOP); check -assert; stat'

# Pre-layout area screen. Requires the IHP CMOS5L typical Liberty file.
area:
	test -f "$(LIBERTY)"
	mkdir -p build
	$(CAD_BIN)yosys -q -l build/area.log -p 'read_liberty -lib "$(LIBERTY)"; read_verilog $(RTL); synth -top $(TOP) -flatten -noabc; dfflibmap -liberty "$(LIBERTY)"; abc -exe yosys-abc -liberty "$(LIBERTY)"; clean; check -assert; stat -liberty "$(LIBERTY)"; hilomap -hicell sg13cmos5l_tiehi L_HI -locell sg13cmos5l_tielo L_LO; check -assert; tee -o build/area.json stat -json -liberty "$(LIBERTY)"; write_verilog -noattr -noexpr build/mapped.v'
	@$(PYTHON) -c 'import json; m=json.load(open("build/area.json"))["design"]; print("Area with ties (um^2)", m["area"])'

# Functional, pre-route simulation only. No pad, wire or cell delays.
mapped-test: area
	$(CAD_BIN)yosys -q -l build/cells.log -p 'read_liberty -ignore_miss_func "$(LIBERTY)"; write_verilog -noattr build/cells.v'
	cd test && $(MAKE) -B SIM=verilator BUILD_ARGS="-j 3 OPT_FAST=-O1" SIM_BUILD=sim_build/vmap COCOTB_RESULTS_FILE=sim_build/vmap/results.xml VERILOG_SOURCES="$(CURDIR)/build/cells.v $(CURDIR)/build/mapped.v $(CURDIR)/test/tb.v"
	$(PYTHON) test/check_run.py $@ test/sim_build/vmap/results.xml

sweep:
	$(PYTHON) tools/timing_sweep.py

# TT_DIR points to a separate checkout of the pinned support tools.
TT_DIR ?= tt
docs:
	test -f "$(TT_DIR)/project_checks.py"
	PYTHONPATH="$(TT_DIR)" $(PYTHON) -B -c 'from project_checks import check_project_docs; check_project_docs(".", "$(PDK)")'

gate:
	test -f "runs/wokwi/final/nl/$(TOP).nl.v"
	test -d "$(PDK_ROOT)/$(PDK)/libs.ref"
	cp "runs/wokwi/final/nl/$(TOP).nl.v" test/gate_level_netlist.v
	cd test && $(MAKE) -B GATES=yes PDK=$(PDK)
	$(PYTHON) test/check_run.py $@

physical-check:
	@command -v docker >/dev/null || { echo 'Missing Docker or compatible docker CLI for Tiny Tapeout hardening'; exit 1; }
	docker info >/dev/null
	test -x "$(TT_DIR)/tt_tool.py"
	$(PYTHON) -c 'from importlib.metadata import version; assert version("librelane") == "3.1.0"'
