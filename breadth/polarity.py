"""Reject an inverted trace, including every driven signal in a wide case."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from firmware import programs,image,predict,read_lines,require
count=0
for c in programs():
    mem=image({'A':c})[1]
    for t in c['trials']:
        true=predict(c,t,mem)
        require(read_lines(c,true)==t['expected'],'invalid positive control')
        for j,b in enumerate(true):
            if b is None:continue
            altered=list(true)
            altered[j]=bytes(1-v for v in b)
            try:read_lines(c,altered)
            except ValueError:count+=1
            else:raise ValueError((c['name'],j))
print('Rejected',count,'single-line polarity inversions at the idle boundary')
