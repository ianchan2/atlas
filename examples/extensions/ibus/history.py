"""Check dated selection, programmer desk and independent pre-simulation forecast."""
from pathlib import Path as P
import hashlib,sys,tempfile,subprocess,os
h=P(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def rows(f):
    for l in (h/f).read_text().splitlines():
        digest,path=l.split(maxsplit=1)
        yield path,digest
if not __debug__:raise SystemExit('enable assertions')
for name,digest in [('selection.sha256','f008b31417a07f912002a9e615f52d1ea5f5314a74bd5f400d2d2a975991eed3'),
                    ('programmer.sha256','1363f1d415074b68853b01e4f27266a0c383b17de91c1fb7d3646c69c2f87e51')]:
    assert sha(h/name)==digest
    for path,pin in rows(name):assert sha(h/path)==pin,path
p='forecast.sha256'
assert sha(h/p)=='a5d27c837baa8b7268db55e07560d0065fc129e35d924db7461de719787b5e8e'
with tempfile.TemporaryDirectory() as d:
    out=P(d)/'input'
    subprocess.run([sys.executable,'-IB',h/'case.py','make',out],check=True)
    assert sha(out/'expected.json')==sha(h/'expected.json')
    for path,pin in rows(p):
        special={'blind/selection/SHA256SUMS':'selection.sha256','blind/desk/SHA256SUMS':'programmer.sha256'}
        base=out if path.startswith('blind/forecast/') else h
        f=base/special.get(path,P(path).name)
        assert sha(f)==pin,path
    # The original kit only had the assembler and fixture in this import path.
    cmd="import sys,runpy;sys.path.insert(0,'../../..');runpy.run_path('listing.py')"
    raw=subprocess.check_output([sys.executable,'-IB','-c',cmd],cwd=h)
    assert raw==(h/'listing.txt').read_bytes()
print('Selection, source, listing and pre-run predictions match.')
