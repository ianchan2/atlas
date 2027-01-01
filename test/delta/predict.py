"""Compute predictions from sealed peer vectors before programming."""
import csv
from pathlib import Path
import sys
def predictions():
    state = 0
    with Path(__file__).with_name("vectors.csv").open() as f:
        for i,row in enumerate(list(csv.reader(f))[1:]):
            c,t,w,s,label = map(int,row)
            old = state
            if w==256:
                state=s
            reply = old!=state
            status = 'emit' if reply else 'repeat' if w==256 else 'reject'
            bits = f'0{label:08b}{state^old:08b}' if reply else ''
            yield i,c,t+w,status,state,t+w+320 if bits else '-',bits,bits.count('0')*16
if __name__=="__main__":
    out=csv.writer(sys.stdout,lineterminator='\n')
    out.writerow('index c rise decision pop start reply sink_ticks'.split())
    out.writerows(predictions())
