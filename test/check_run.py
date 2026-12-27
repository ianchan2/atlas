"""Reject missing or skipped baseline tests even when a simulator exits zero."""
import sys
from xml.etree import ElementTree

from cocotb_tools.check_results import get_results
from pathlib import Path

report = Path("test/results.xml")
count, failures = get_results(report)
cases = ElementTree.parse(report).findall(".//testcase")
passed = {(t.get("classname"), t.get("name")) for t in cases
          if not any(t.find(k) is not None for k in ("skipped", "failure", "error"))}
required = {("test", "test_project")}
if sys.argv[1:] != ["stock"]:
    required.add(("compare", "compare_pins"))
if failures or count != len(cases) or required - passed:
    raise SystemExit(f"Invalid run: {failures} failures, missing {required - passed}")
print(f"Verified {count} test case(s) in {report}")
