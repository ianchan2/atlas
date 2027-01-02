# SPDX-License-Identifier: Apache-2.0
"""Check the offline browser circuit against the full lockstep workload."""
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'test/lockstep'))
import run

with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    rng=Random(0x6ad8)
    jobs=list(run.boundaries())+[run.random_job(rng,i) for i in range(192)]
    expected,_=run.generate(folder,jobs)
    run.simulate(folder,expected)
    subprocess.run(['node', HERE/'compare.js'],cwd=folder,check=True)
