"""Reject missing or skipped pin tests even when a simulator exits zero."""
import sys
from xml.etree import ElementTree

from cocotb_tools.check_results import get_results
from pathlib import Path

report = Path(sys.argv[2] if len(sys.argv) > 2 else "test/results.xml")
count, failures = get_results(report)
cases = ElementTree.parse(report).findall(".//testcase")
passed = {(t.get("classname"), t.get("name")) for t in cases
          if not any(t.find(k) is not None for k in ("skipped", "failure", "error"))}
required = {("test", "test_project")}
if sys.argv[1] != "stock":
    required.update({("compare", "compare_pins"), ("spi_modes", "all_modes"),
                     ("i2c_rates", "both_rates"), ("uart_rx", "receive_8n1"),
                     ("feedback", "pin_history"), ("receipts", "lost_receipt")})
if failures or count != len(cases) or required - passed:
    raise SystemExit(f"Invalid run: {failures} failures, missing {required - passed}")
print(f"Verified {count} test case(s) in {report}")
