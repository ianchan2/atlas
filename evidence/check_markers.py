"""Verify archived Magic rectangles against placement.json. No CAD or PDK needed.

Run python3 evidence/check_markers.py. Optionally pass the directory holding
the original evidence files. This checks containment, not the DRC rules.
"""
import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import zlib

HERE = Path(__file__).resolve().parent
EVIDENCE = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE


def read(name, folder=EVIDENCE):
    return json.loads((folder / name).read_bytes())


def check(ok, detail):
    if not ok:
        raise SystemExit(f"Mismatch in {detail}")


def verify():
    marks = read("markers.json")
    place = read("placement.json")
    exits = read("flow-exits.json", HERE)
    blocks = read("marker-deltas.json", HERE)
    hashes = marks["sha256"]
    check(place["def_sha256"] == hashes["def"], "placement DEF")
    check(exits["receipts_sha256"] == read("checks.json")["receipts"], "receipts")
    check(all(hashes[k] == v for k, v in exits["common_sha256"].items()), "flow inputs")
    check(hashes["route_exit"] == sha256(b"2\n").hexdigest(), "original exit")
    for section, code in [("original_66_to_76", 2), ("conditional_67_to_76", 0)]:
        record = exits[section]
        check(record["exit_code"] == code and record["source_sha256"]["route.exit"]
              == sha256(f"{code}\n".encode()).hexdigest(), section)

    sites = [(n.replace("\\", ""), x, y, x+w, y+h) for n,x,y,w,h in place["memory"]]
    check(len(sites) == 7 and blocks.keys() == marks["rules"].keys(), "inventory")
    # Keep the exact raw order, including duplicate rectangles and the trailer.
    sep = b"-" * 40 + b"\n"
    report = sha256(b"tt_um_ianchan2_proto\n" + sep)
    overall = Counter()
    minimum = None
    for rule, encoded in blocks.items():
        report.update(rule.encode() + b"\n" + sep)
        digest = sha256()
        counts = Counter()
        closest = None
        # Per rule, four signed big-endian changes from the previous box in nm.
        data = zlib.decompress(base64.b64decode(encoded, validate=True))
        a = b = c = d = 0
        for da, db, dc, dd in struct.iter_unpack(">4i", data):
            a, b, c, d = a+da, b+db, c+dc, d+dd
            box = [a, b, c, d]
            owners = [(n, min(a-x, b-y, u-c, v-d)) for n,x,y,u,v in sites
                      if x < a < c < u and y < b < d < v]
            check(len(owners) == 1, (rule, box, owners))
            name, inset = owners[0]
            counts[name] += 1
            if closest is None or inset < closest:
                closest, nearest = inset, box
            digest.update(struct.pack(">4i", *box))
            row = "".join(f" {n//1000}.{n%1000:03d}um" for n in box)
            report.update(row.encode() + b"\n")
        report.update(sep)
        check(marks["rules"][rule] == dict(inside=dict(counts), count=sum(counts.values()),
              minimum_nm=closest, nearest_nm=nearest, ordered_sha256=digest.hexdigest()), rule)
        overall.update(counts)
        minimum = closest if minimum is None else min(minimum, closest)
    total = sum(overall.values())
    report.update(f"[INFO] COUNT: {total}\n[INFO] Should be divided by 3 or 4\n\n".encode())
    check(report.hexdigest() == hashes["raw"], "reconstructed raw report SHA-256")
    check(dict(overall) == marks["inside"] and total == marks["raw_magic"], "site counts")
    check(marks["outside"] == 0 and minimum == marks["minimum_inset_nm"], "minimum inset")
    check(total == marks["xml_entries"] + sum(marks["raw_only"].values()), "XML count")
    print(f"Magic DRC failed. All {total:,} raw markers strictly inside SRAM. "
          f"Minimum inset {minimum} nm. Raw SHA-256 {report.hexdigest()}")


if __name__ == "__main__":
    verify()
