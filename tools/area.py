# SPDX-License-Identifier: Apache-2.0
"""Count mapped CMOS5L sites against the empty 8x4 DEF. No placement model."""
import argparse
import json
import re
from decimal import Decimal
from pathlib import Path


def measure(report, lef, template):
    cells = report["design"]["num_cells_by_type"].copy()
    cells.pop("$scopeinfo", None)
    site = re.search(r"^SITE\s+CoreSite\b.*?SIZE\s+([.\d]+) BY ([.\d]+)", lef, re.M | re.S)
    sw, sh = map(Decimal, site.groups())
    sizes = re.findall(r"^MACRO (sg13cmos5l_\S+)\s.*?^  SIZE ([.\d]+) BY ([.\d]+)",
                       lef, re.M | re.S)
    width = {}
    for name, w, h in sizes:
        if Decimal(h) != sh or Decimal(w) % sw or name in width:
            raise ValueError(f"Unexpected cell geometry for {name}")
        width[name] = int(Decimal(w) / sw)
    unknown = cells.keys() - width.keys()
    if not cells or unknown:
        raise ValueError(f"Missing mapped cells or LEF footprints for {unknown}")
    mapped = sum(width[k] * count for k, count in cells.items())
    rows = re.findall(r"^ROW \S+ CoreSite .*? DO (\d+) BY 1 STEP (\d+) 0 ", template, re.M)
    scale = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", template)[1])
    if len(rows) != 186 or any(int(n) != 3580 or int(step) != sw * scale for n, step in rows):
        raise ValueError("Expected the 8x4 TT CMOS5L template rows")
    gross = sum(int(n) for n, _ in rows)
    print(f"{sum(cells.values())} cells, including {cells.get('sg13cmos5l_tiehi', 0)} high "
          f"and {cells.get('sg13cmos5l_tielo', 0)} low ties")
    print(f"{mapped} / {gross} gross sites ({100*mapped/gross:.3f}%)")
    print(f"LEF {mapped*sw*sh:.4f} um^2, Liberty {report['design']['area']:.4f} um^2")
    # Provisional screen only. Actual usable rows come from a floorplan.
    budget = gross * 9 // 20
    if mapped > budget:
        raise SystemExit(f"Exceeds 50% of 90% usable by {mapped-budget} sites")
    print(f"PASS provisional area screen, {budget-mapped} sites to assumed cap {budget}")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("lef", type=Path)
    args.add_argument("template", type=Path)
    args.add_argument("--report", type=Path, default=Path("build/area.json"))
    paths = args.parse_args()
    measure(json.loads(paths.report.read_text()), paths.lef.read_text(), paths.template.read_text())
