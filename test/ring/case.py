# SPDX-License-Identifier: Apache-2.0
"""Join two Atlas wrappers with six strobe/data pairs. No host transactions in flight."""
from pathlib import Path
import sys, json, gzip, shutil, argparse, os, subprocess, tempfile
from hashlib import sha256
from array import array
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(HERE),str(ROOT)]
from fixture import Bench,host,join,receive
from examples.extensions import run
from program import receive as listener, transmit

BOARD=('left','right')
PERIOD=(16668,19998)
PHASE=(0,527)
STEP=(48,40)
SEEDS=[(4050000,37,73),(8550000,253,0),(8800000,253,0)]


def schedule(d, side, flip=True):
    bit=STEP[side]
    source,(image,report)=join({k:(listener if k in 'ACF' else transmit)(k,bit) for k in 'ABCDEF'})
    (d/'boot.asm').write_text(source)
    b=Bench(60)
    b.boot(image)
    for dst,src in [('B','A'),('D','C'),('E','F')]:
        b.cmd(host.route(dst,src))
    for lane in 'ABCDEF':
        b.cmd(host.service(lane,1 if lane in 'ACF' else 4))
    finish=9000000000//PERIOD[side]
    b.tick(finish-len(b))
    for ns,*seeds in SEEDS:
        x=seeds[side]
        if not x:
            continue
        t=ns*1000//PERIOD[side]
        b.overlay(t,bit,ui_mask=8)
        for i,v in enumerate(f'{x:08b}{x^255:08b}'):
            b.overlay(t+(2+i)*bit+(bit//2 if v=='1' else 0),bit//2,ui_mask=16)
    if flip and side==1:
        # Flip bit 0 of the first UART byte at the receiver, after
        # two lead periods and one start bit from the left strobe.
        b.overlay(428367,40,pad_mask=1)
    b.save(d)
    return b


def simulate(folder, kit, model):
    binary=Path(shutil.which('iverilog')).resolve().parent
    d=folder/model
    d.mkdir()
    for board, filename in zip(BOARD,['stim.txt','right.txt']):
        shutil.copyfile(folder/board/'stim.txt',d/filename)
    mem=[kit/n for n in run.PROFILE['models'] if 'sg13cmos5l_sram/' in n]
    others=[kit/n for n in run.PROFILE['models'] if kit/n not in mem]
    cmd=[binary/'iverilog','-g2012','-DFUNCTIONAL','-s','cold','-o','sim']
    if model=='rtl':
        cmd.extend(mem+[ROOT/n for n in run.PROFILE['files'] if n.startswith('src/')])
    else:
        (d/'opts').write_text('+timescale+1ns/1ps\n')
        cmd.extend(['-DGL_TEST','-DSIM','-f','opts',*mem,*others,ROOT/'physical/gates.v'])
    cmd.append(HERE/'link.sv')
    env=dict(os.environ,TMPDIR=str(d))
    if (binary.parent/'lib').exists():
        env['OSS_CAD_HOME']=str(binary.parent)
    for label,args in [('compile',cmd),('run',[binary/'vvp','-N','sim'])]:
        with (d/(label+'.log')).open('xb') as log:
            subprocess.run(args,cwd=d,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    return [d/'out.hex',d/'right.hex']


def inputs(d, flip):
    from validate import PINS, ROUTE, CLOCK, LINK_PS
    assert ROUTE == ('uart','pwm','manchester')
    assert PINS == {'uart':(4,4),'pwm':(7,2),'manchester':(5,1)}
    assert CLOCK == tuple(zip(PERIOD, PHASE, STEP)) and LINK_PS == 1800
    scheduled=[]
    for side, board in enumerate(BOARD):
        target=d/board
        target.mkdir()
        b=schedule(target,side,flip)
        setup=b.calls[-1]['close']+11
        assert len(b.calls)==10 and setup*PERIOD[side]<4050000000
        assert all((v>>8)&7==4 for v in b.stim[setup:])
        # Verify every external input on both boards after configuration.
        # UI3/UI4 carry the externally injected Manchester messages. Outside
        # bit 0 in the fixture controls one timed inversion, never a chip pin.
        external=array('I',[0x3fcff])*len(b)
        for ns,*seeds in SEEDS:
            value=seeds[side]
            if not value:
                continue
            tick=ns*1000//PERIOD[side]
            span=STEP[side]
            for t in range(tick,tick+span):
                external[t]^=0x800
            for t in range(tick+2*span,tick+18*span):
                j,offset=divmod(t-tick-2*span,span)
                level=((value>>(7-j%8))&1) ^ (j>=8) ^ (offset>=span//2)
                if not level:
                    external[t]^=0x1000
        if side and flip:
            for t in range(428367,428407):
                external[t]^=1
        assert b.stim[setup:]==external[setup:]
        scheduled.append(b)
    return scheduled


def verify(d, traces, flip):
    import validate
    for side, path in enumerate(traces):
        folder=d/BOARD[side]
        run.headers(folder,path)
        receive(folder,path)
        raw=bytes.fromhex(path.read_text())
        # Only the strobes and serial host bit can change on dedicated outputs.
        assert all(x&0x4e == 0x42 for x in raw[::3])
    result=validate.check(*traces,flip=flip)
    if flip:
        rejects=validate.controls(*traces)
        assert len(rejects)==10
        # Verify the actual arrival spans the intended receiving cell.
        out,enable=validate.read(traces[0].read_bytes(),0)
        trigger,value=next((t,v) for t,v in validate.decode(0,'uart',out,enable) if t>510000)
        a=validate.arrival(0,trigger+3*STEP[0])
        b=validate.arrival(0,trigger+4*STEP[0])
        assert value==34 and abs(a-428367)<=1 and abs(b-428407)<=1
        result['altered_traces_rejected']=len(rejects)
    return result


def exercise(d,flip,kit):
    label='flip' if flip else 'clean'
    d.mkdir()
    scheduled=inputs(d,flip)
    archives=[HERE/f'{label}-{side}.hex.gz' for side in BOARD]
    if kit:
        rtl=simulate(d,kit,'rtl')
        paths=simulate(d,kit,'gate')
        for source,filename in zip(BOARD,('stim.txt','right.txt')):
            assert all((d/model/filename).read_bytes()==(d/source/'stim.txt').read_bytes()
                       for model in ('rtl','gate'))
        assert all(g.read_bytes()==r.read_bytes() for g,r in zip(paths,rtl))
        assert all(g.read_bytes()==gzip.decompress(p.read_bytes()) for g,p in zip(paths,archives))
    else:
        paths=[d/side/'out.hex' for side in BOARD]
        for path,archive in zip(paths,archives):
            path.write_bytes(gzip.decompress(archive.read_bytes()))
    summary=verify(d,paths,flip)
    print(label, summary, flush=True)
    for board,b,path in zip(BOARD,scheduled,paths):
        assert len(path.read_bytes())==7*len(b)
        summary[board]={'clocks':len(b),'trace':run.sha(path),
                        **{name:run.sha(d/board/name) for name in ('boot.asm','stim.txt','calls.json')}}
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--kit',type=Path)
    args=parser.parse_args()
    if bool(args.kit) != bool(args.out):
        parser.error('use --out and --kit together')
    run.verify(ROOT,run.PROFILE['files'])
    kit=args.kit.resolve() if args.kit else None
    if kit:
        run.verify(kit,run.PROFILE['models'])
    with tempfile.TemporaryDirectory() as scratch:
        base=Path(scratch)
        if args.out:
            base=args.out.resolve()
            base.mkdir()
        results={key:exercise(base/key,key=='flip',kit) for key in ('clean','flip')}
        assert results==json.loads((HERE/'receipt.json').read_bytes())
        print('PASS', 'fresh RTL and gates' if kit else 'recorded traces',
              '1980002 clocks, two autonomous paths and recovery')


if __name__=='__main__':
    main()
