# Run from the project root. No target starts a cloud job or installs packages.
export COCOTB_RANDOM_SEED ?= 20270118
PYTHON ?= python3
PDK := ihp-sg13cmos5l
TOP := tt_um_ianchan2_proto

# The Darwin suite's bin/vvp launcher overwrites the virtualenv's Python.
# Use the underlying pair only when an explicit suite directory is supplied.
ifdef OSS_CAD_HOME
CAD_BIN := $(OSS_CAD_HOME)/bin/
export PATH := $(PATH):$(OSS_CAD_HOME)/bin
ifeq ($(shell uname -s),Darwin)
export ICARUS_BIN_DIR := $(OSS_CAD_HOME)/libexec
endif
endif

.PHONY: check stock test lint formal sweep docs gate physical-check
check: lint test formal sweep

stock:
	cd test && $(MAKE) -B COCOTB_TEST_MODULES=test
	$(PYTHON) test/check_run.py $@

test:
	cd test && $(MAKE) -B
	$(PYTHON) test/check_run.py $@

lint:
	$(CAD_BIN)verilator --lint-only -Wall -Wno-DECLFILENAME --top-module $(TOP) src/project.v

formal:
	mkdir -p build
	$(CAD_BIN)sby -f -d build/formal test/baseline.sby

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
