"""Export readable assembly and a complete image for one example."""
import argparse
import json
from pathlib import Path
import sys
from hashlib import sha256

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'breadth'),str(ROOT)]
from firmware import check,programs,source,asm
from atlas_host import boot_stream

def build(card):
    count=len(card['trials'][0]['tx'])
    lines=[f'.lane A {count}',source(card)]
    for lane in 'BCDEF':
        if lane=='B' and 'listener' in card:
            width=len(card['listen_expect'](card['trials'][0]))
            lines.extend([f'.lane B {width}',card['listener'].replace(' IN ',' UI5 ')])
        else:lines.extend(['.lane '+lane,'HALT'])
    text='\n'.join(lines)+'\n'
    data,listing=asm.compile_source(text)
    return text,data,listing

def generate(card,path):
    check(card)
    text,data,listing=build(card)
    path.mkdir(parents=True)
    (path/'example.asm').write_text(text)
    (path/'image.bin').write_bytes(data)
    (path/'boot.bin').write_bytes(boot_stream(data))
    (path/'listing.json').write_text(json.dumps(listing,indent=2)+'\n')
    record=dict(name=card['name'],scope=card['scope'],source=card['url'],clock_MHz=card['clock'],
        image=sha256(data).hexdigest(),loopback='UO1 to UI5' if 'listener' in card else None,
        trials=card['trials'],listener_rx=[card['listen_expect'](t) for t in card['trials']] if 'listener' in card else None)
    (path/'trials.json').write_text(json.dumps(record,default=lambda a:a.hex(),indent=2)+'\n')
    print(card['name'],str(card['clock'])+' MHz',len(data),'image bytes')
    print(record['image'])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('name',nargs='?',default='',help='name or substring')
    p.add_argument('--out',type=Path,help='fresh output directory')
    a=p.parse_args()
    cards=list(programs()) + list(programs(sorted((ROOT/'examples/packets').glob('*.py'))))
    import collection
    for group in collection.SETS:
        cards.extend(programs(collection.files(group)))
    hits=[c for c in cards if a.name.casefold() in c['name'].casefold()]
    exact=[c for c in hits if a.name.casefold()==c['name'].casefold()]
    if exact:hits=exact
    if not hits:p.error('no such example')
    if a.out:
        if len(hits)!=1:p.error('choose one example')
        generate(hits[0],a.out)
    else:
        for c in hits:print(c['name'])
if __name__=='__main__':main()
