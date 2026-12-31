"""Run python3 -IB listing.py from the kit directory to regenerate listing.txt on stdout."""
from pathlib import Path
from hashlib import sha256
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import join
_, (image, report) = join({'A': Path('A.asm').read_text()})
a = report['banks']['A']
print('Lane A padded bank SHA256', sha256(image[6:518]).hexdigest())
print('Used words', a['used'])
print('Entry 0', a['entries'][0])
for row in a['rows']:
    print(f"{row['pc']:03} {row['word']}  {row['source']}")
