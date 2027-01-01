#!/usr/bin/env bash
# Called on the guide just after stripe extension, then on the repaired design.
set -euo pipefail
D="$RUNNER_TEMP/proof"
case "$1" in
    guide)
        z="$2/src/runs/compare/22-project-extendpowerstripes"
        cp "$z/recheck/"{readings.json,psm.log} "$D/"
        python3 -IB - "$z" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys
stage = Path(sys.argv[1])
odb = stage / 'tt_um_ianchan2_proto.odb'
p = stage / 'recheck'
r = json.loads((p / 'readings.json').read_bytes())
assert Path(r['odb']) == odb and r['digest'] == sha256(odb.read_bytes()).hexdigest()
stem = 'design__power_grid_violation__count'
log = (p / 'psm.log').read_text()
for rail in ('VPWR', 'VGND'):
    key = stem + '__net:' + rail
    print(rail, 'violations before and after extension:', r['before'][key], r['after'][key])
    assert r['after'][key] == 0 and (p / (rail+'.rpt')).stat().st_size == 0
    assert log.count('[INFO PSM-0040] All shapes on net '+rail+' are connected.') == 1
assert r['after'][stem] == 0 and 'PSM-0025' not in log and '[ERROR' not in log
PY
        ;;
    edit)
        r="$2/src/runs/compare/60-openroad-irdropreport"
        cp "$r/"{irdrop.rpt,or_metrics_out.json} "$D/"
        (cd "$r"; sha256sum net-VPWR.csv net-VGND.csv) > "$D/terminals.sha256"
        python3 -IB ci/rails.py "$r" | tee "$D/rails.json"
        ;;
    *) exit 2;;
esac
