#!/bin/bash
# Check the current RTL from the repo, then demonstrate the raw-address mistake.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
mkdir -p build
out=$(mktemp -d "$PWD/build/address.XXXXXXXX")
echo "Proof files in $out"
mkdir -p "$out/stage"
cp src/{engine,link,project,queue,word_legal}.v "$out/stage/"
cp test/address/{bank.svh,link.svh,proof.sby,witness.sv} "$out/"
cd "$out"
python3 -B - <<'PY'
from pathlib import Path

for unit, monitor, marker in (
    ("project", "bank", "assign inst[i] = words[pc | addr[5:0]];"),
    ("link", "link", "assign addr = header ? 8'b0 : word_index;"),
):
    src = Path(f"stage/{unit}.v").read_text()
    if src.count(marker) != 1:
        raise SystemExit(f"Review {unit} assertion insertion before continuing")
    assertions = Path(monitor + ".svh").read_text()
    Path(f"stage/checked_{unit}.sv").write_text(src.replace(marker, marker + "\n" + assertions))
PY
sby -f -d prove proof.sby > proof.log || { tail -30 proof.log; exit 1; }
grep 'successful proof by k-induction' proof.log
test "$(grep -c '^; yosys-smt2-assert ' prove/model/design_smt2.smt2)" -eq 12
rtl=(stage/{project,engine,word_legal,link,queue}.v)
iverilog -g2012 -s witness -o witness.vvp "${rtl[@]}" witness.sv
vvp witness.vvp | tee witness.log
iverilog -g2012 -DBAD_RAW -s witness -o negative.vvp "${rtl[@]}" witness.sv
if vvp negative.vvp > negative.log 2>&1; then
    echo 'Unexpected success on missing clamp' >&2
    exit 1
fi
grep -F 'lane=0 raw=fe old=0 proposed=62' negative.log
echo 'PASS including expected negative control'
