#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Yosys synthesis estimate under identical scripts. No constraints or routing."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
KIT = Path(os.environ["KIT"]).resolve()
BASE = Path(sys.argv[1]).resolve()
if not __debug__:
    raise SystemExit("Enable Python assertions")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measure(folder, link, whole):
    shutil.copyfile(link, folder / "link.v")
    pre = ("read_liberty -lib prog.lib trace.lib\nread_verilog -sv *.v\n"
           "hierarchy -check -top tt_um_ianchan2_proto\n" if whole else
           "read_verilog -sv link.v\nchparam -set LANES 6 proto_link\n"
           "hierarchy -check -top proto_link\n")
    script = pre + """synth -flatten -noabc
check -assert
dfflibmap -liberty std.lib
abc -liberty std.lib
clean
stat -liberty std.lib
"""
    (folder / "estimate.ys").write_text(script)
    run = subprocess.run(["yosys", "-Q", "estimate.ys"], cwd=folder,
                         env=dict(os.environ, TMPDIR=str(folder)), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    if run.returncode:
        raise RuntimeError(run.stdout[-3000:])
    report = run.stdout.rsplit("Printing statistics.", 1)[-1]
    if whole:
        for count, name in ((6, "512x16_c2_bm_bist"), (1, "64x16_c2")):
            assert re.search(rf"\b{count}\s+-\s+RM_IHPSG13_1P_{name}\b", report), report
    snippets = [row.strip() for row in report.splitlines() if
                "RM_IHPSG13" in row or "Chip area" in row or "sequential" in row or
                "sg13g2_dff" in row or "sg13cmos5l_df" in row or "cells" in row]
    print("candidate" if link.parent == HERE else "original", " ".join(snippets), flush=True)
    return float(re.search(r"Chip area for module .*?: ([\d.]+)", report)[1])


with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    print(subprocess.check_output(["yosys", "-V"], text=True).strip())
    for name, lib in [
        ("std", "sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell"),
        ("prog", "sg13cmos5l_sram/lib/RM_IHPSG13_1P_512x16_c2_bm_bist"),
        ("trace", "sg13cmos5l_sram/lib/RM_IHPSG13_1P_64x16_c2"),
    ]:
        p = KIT / (lib + "_typ_1p20V_25C.lib")
        print(digest(p), p.name)
        shutil.copyfile(p, d / (name + ".lib"))
    for src in sorted((BASE / "src").glob("*.v")):
        shutil.copyfile(src, d / src.name)
    for whole in (False, True):
        print("wrapper excluding SRAM" if whole else "link, LANES=6", flush=True)
        old = measure(d, BASE / "src/link.v", whole)
        new = measure(d, HERE / "candidate.v.in", whole)
        print(f"old={old:.3f} new={new:.3f} delta={new-old:+.3f} ({100*(new/old-1):+.3f}%)")
