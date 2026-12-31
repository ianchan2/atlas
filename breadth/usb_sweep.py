import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from firmware import image,predict,inspect,require
from cards.usb import CASES,trial
card=CASES[0]
_,mem=image({'A':card})
counts={}
for i in range(2048):
    t=trial(i)
    act=predict(card,t,mem)
    require(inspect(card,t,act)=='rejected','mutation')
    n=(act[1].index(1)-act[0].index(0))//60-32
    counts[n]=counts.get(n,0)+1
print(json.dumps(counts))
