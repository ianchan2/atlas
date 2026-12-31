"""Recreate six OpenSTA input decks next to a repaired run. Never invokes STA."""
import argparse
import os
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import repair as r

def decks(edit,pdk,lock):
    kit=r.safe((pdk/r.PDK).resolve(strict=True))
    r.require(kit.is_relative_to(pdk),'kit outside PDK root')
    root=edit/r.RUN
    nl=root/'56-openroad-fillinsertion'/(r.TOP+'.nl.v')
    spef=root/'58-openroad-rcx/nom'/(r.TOP+'.nom.spef')
    tail=(HERE/'reports.tcl').read_bytes()
    for mode in ('main90','fixed90'):
        sdc=(r.PACKET/'sta'/(mode+'.sdc')).read_bytes()
        for corner in ('nom_slow_1p08V_125C','nom_typ_1p20V_25C','nom_fast_1p32V_m40C'):
            libs=[kit/f for f in lock['pdk_checks'] if f.endswith('.lib') and '_'+corner.split('_')[1]+'_' in f]
            r.require(len(libs)==4,'need four timing libraries')
            cmds=['set sta_report_default_digits 6',
                'set_cmd_units -time ns -capacitance pF -current mA -voltage V -resistance kOhm -distance um',
                f'define_corners {corner}',*[f'read_liberty -corner {corner} {{{lib}}}' for lib in libs],
                f'read_verilog {{{nl}}}','link_design '+r.TOP,'read_sdc run.sdc',
                f'read_spef {{{spef}}}',f'sta::set_scene {corner}','write_sdc effective.sdc']
            yield 'atlas_'+corner+'_'+mode,{'run.sdc':sdc,'run.tcl':('\n'.join(cmds)+'\n').encode()+tail}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('edit','output','pdk_root'):p.add_argument(k,type=Path)
    a=p.parse_args()
    for d in (a.edit,a.output,a.pdk_root):
        r.safe(d)
        r.require(d==d.resolve(),'use canonical paths')
    r.require(a.edit.parent==a.output.parent and not a.output.is_relative_to(a.pdk_root),'need new sibling')
    fp,lock=r.bind(r.PACKET)
    r.pdk_files(a.pdk_root,lock)
    r.check_views(a.edit,{k:v for k,v in fp['after'].items() if k.endswith(('.nl.v','.spef'))})
    a.output.mkdir(mode=0o700)
    for name,files in decks(a.edit,a.pdk_root,lock):
        for f,data in files.items():r.put(a.output/name/f,data)
        print(name)
    print('Decks prepared only. No timing run.')

if __name__=='__main__':
    os.umask(0o077)
    try:main()
    except (OSError,ValueError,KeyError) as exc:sys.exit('HOLD. '+str(exc))
