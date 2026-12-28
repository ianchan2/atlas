"""Reject skipped, failed, duplicate or missing cases across one or more runs."""
from pathlib import Path
import sys
from xml.etree import ElementTree

from cocotb_tools.check_results import get_results

required = {("test", "test_project")}
if sys.argv[1] == "concurrency":
    required = {("concurrency", "schedule_sweep")}
elif sys.argv[1] != "stock":
    required.update({("compare", "compare_pins"), ("spi_modes", "all_modes"),
                     ("i2c_rates", "both_rates"), ("uart_rx", "receive_8n1"),
                     ("feedback", "pin_history"), ("receipts", "lost_receipt"),
                     ("delay_pins", "reconfigure"), ("reaction", "simultaneous_inputs")})

passed = set()
for filename in sys.argv[2:] or ["test/results.xml"]:
    report = Path(filename)
    count, failures = get_results(report)
    cases = ElementTree.parse(report).findall(".//testcase")
    if failures or count != len(cases) or not count:
        raise SystemExit(f"Invalid run in {report} with {count} cases and {failures} failures")
    for case in cases:
        key = case.get("classname"), case.get("name")
        if key in passed or any(case.find(k) is not None for k in ("skipped", "failure", "error")):
            raise SystemExit(f"Invalid or duplicate test {key} in {report}")
        passed.add(key)
if required - passed:
    raise SystemExit(f"Missing tests {required - passed}")
print(f"Verified {len(passed)} test case(s) for {sys.argv[1]}")
