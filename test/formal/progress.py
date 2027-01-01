# SPDX-License-Identifier: Apache-2.0
"""Live SAT checks of completion, queue recovery and loader obligations."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path('test/formal').resolve()))
from run import TOPS, frozen, variants, point, show, execute, SUCCESS, FAILURE, WITNESS

HERE = Path(__file__).resolve().parent
EDITS = {
    'link': ('load', '!expired && word_index <= LAST && last_bit;',
             '!expired && word_index <= LAST && last_bit && live;', 'we word_index wdata live'),
    'engine': ('limit', "age <= age + 1'b1;", "age <= age + 2'd2;", 'age credit busy deadline_due'),
    'queue': ('drain', 'if (purge && purgeable)', "if (1'b0 && purge && purgeable)",
              'stopped tx_used rx_used purge recover')
}

def example(kind):
    # All three witnesses begin at a sampled clear.
    seq=[point(1, clear=1)]
    if kind=='link':
        bits=f'{0x6ad811111100a55a:064b}'
        for t in range(2,131):
            strobe=t>=4 and t%2==0
            bit=int(bits[(t-4)//2]) if strobe else 0
            seq.append(point(t,clear=0,cs_n=int(t==2),stb=int(strobe),din=bit))
        seq.append(point(130,live=0,we=1,addr=0,wdata=0xa55a))
        return 130, ' '.join(seq)
    if kind=='engine':
        for t in range(2,13):
            seq.append(point(t,clear=0,start=int(t==2),count=1,deadline_code=0,
                             instruction=0x1600 if t==3 else 0x6fff))
        seq += [point(11,age=8,busy=1,u_oe=1,fault=5),point(12,busy=0,u_oe=0)]
        return 12, ' '.join(seq)
    # Publish seven normal results then one fault with a second input queued.
    for t in range(2,31):
        seq.append(point(t,clear=0,count=1,paused=0,step=0,commit=0,
                         push=int((t<=16 and t%2==0) or t in (17,29)),data=t,
                         busy=int(4<=t<=18 and t%2==0),stage=0,
                         done=int(4<=t<=16 and t%2==0),fault=5 if t==18 else 0,
                         pop=int(19<=t<=26),purge=int(t==27),recover=int(t==28)))
    seq.extend(point(t,start=int(t%2)) for t in range(2,19))
    seq.extend(point(t,p_pre=1) for t in range(19,29))
    seq += [point(19,stopped=1,rx_used=8,tx_used=1),point(26,failed_head=1,forward_data=5),
            point(27,purgeable=1,recoverable=0),point(28,recoverable=1),
            point(29,drained=1),point(30,start=1,tx_head=29)]
    return 30,' '.join(seq)


def main():
    files=frozen()
    for kind,(monitor,old,new,view) in EDITS.items():
        src,top=TOPS[kind]
        rtl=files[src]
        assert rtl.count('endmodule')==rtl.count(old)==1
        if kind=='engine':
            rtl=files['word_legal']+files['codec']+rtl
        design=rtl.rsplit('endmodule',1)
        design=design[0]+'\n'+(HERE/(monitor+'.svh')).read_text()+'\nendmodule'+design[1]
        for i,(label,params) in enumerate(variants(kind)):
            config=f'chparam {params} {top}\n' if params else ''
            sat=('read_verilog -sv dut.sv\n'+config+f'hierarchy -check -top {top}\n'
                 'proc\nflatten\nopt\nmemory\nopt_clean\ncheck -assert\nsat -timeout 15 ')
            proof=sat+'-seq 2 -set-at 1 p_pre 1 -prove p_ok 1 -prove-skip 1 '+show(view)
            def run(test,body,cmd,result):
                execute((label+'/'+test,body,cmd,result),'--verbose' in sys.argv)
            run(monitor,design,proof+' -verify',SUCCESS)
            if i==0:
                # Engine witness and negative control use A. The property covers all masks.
                n,seq=example(kind)
                run('from-clear',design,sat+f'-seq {n} '+seq+' '+show(view),WITNESS)
                run('mutant',design.replace(old,new),proof+' -falsify',FAILURE)

if __name__=='__main__':
    if not __debug__ or sys.argv[1:] not in ([],['--verbose']):
        raise SystemExit('Usage: python3 -IB test/formal/progress.py [--verbose]')
    main()
