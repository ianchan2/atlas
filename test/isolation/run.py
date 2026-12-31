# SPDX-License-Identifier: Apache-2.0
"""One-edge relational induction on the checked-in six-lane wrapper."""
import argparse
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(Path('test/formal').resolve()), str(HERE)]
import run as unit
from mutants import MUTANTS

TOP = 'tt_um_ianchan2_proto'
PEERS = (0,2,3,4,5)
if not __debug__:
    sys.exit('Assertions required')


def cut(mod):
    """Expose every rising-edge flop and the seven SRAM interfaces."""
    wires, ports, cells = mod['netnames'], mod['ports'], mod['cells']
    mod['attributes'].pop('top', None)
    def bits(name):
        return wires[name]['bits']

    def port(name, values, direction='output'):
        assert values and name not in ports and name not in wires, name
        ports[name] = dict(direction=direction, bits=values)
        wires[name] = dict(hide_name=0, attributes={}, bits=values)

    future, private, macros, parser = {}, set(), {}, set()
    for name, c in list(cells.items()):
        kind, p = c['type'], c['connections']
        if kind.startswith('RM_'):
            macros[name] = cells.pop(name)
        elif kind == '$dff':
            assert int(c['parameters']['CLK_POLARITY'],2) and p['CLK'] == bits('clk')
            assert not future.keys() & set(p['Q']) and len(p['Q']) == len(p['D'])
            future.update(zip(p['Q'], p['D']))
            if any(k in name for k in ('bank[1].', 'trace.', 'bridge.', 'link.')):
                private.update(p['Q'])
            if 'link.' in name:
                parser.update(p['Q'])
            del cells[name]
        else:
            assert kind.startswith('$') and not any(k in kind for k in ('ff','mem','latch','any','init')), kind

    for k in ('image','backup','live','counts','pinmap'):
        private.difference_update(bits(k))
    for k in 'image backup paused'.split():
        private.add(bits(k)[1])
    for k in ('page[1] fault_view trace_lane trigger_pc trigger_mode '
              'ui_meta ui_sync ui_prev u_meta u_sync u_sample u_prev').split():
        private.update(bits(k))
    for k in ('mode halted waiting overrun remaining event_byte cfg cfg_valid host_sample '
              'saved_fault deadline_code captured_status').split():
        private.update(bits('bank[1].'+k))

    shared = sorted(future.keys() - private)
    assert private <= future.keys() and (len(future), len(shared)) == (3462, 2642)
    # A clock net must have no combinational fanout after removing edge cells.
    assert not any(bits('clk')[0] in v for c in cells.values() for v in c['connections'].values())
    port('common', shared, 'input')
    port('other', sorted(private), 'input')
    port('common_d', [future[q] for q in shared])
    print('Flop bits:',len(shared),'shared +',len(private),'private',flush=True)

    # Witnesses only. Other than link internals and serial input history,
    # require even B, the bridge and the trace registers to start identically.
    serial = {q for k in ('ui_meta','ui_sync','ui_prev') for q in bits(k)[:3]}
    port('match', sorted(private - parser - serial))
    assert len(macros) == 7
    for i in range(7):
        c = macros.pop(f'bank[{i}].program_store' if i < 6 else 'trace.events')
        p = c['connections']
        port(f'dout{i}', p['A_DOUT'], 'input')
        assert p['A_CLK'] == bits('clk') and p['A_DLY'] == ['1']
        if i < 6:
            assert c['type'] == 'RM_IHPSG13_1P_512x16_c2_bm_bist'
            assert p['A_BM'] == ['1']*16 and p['A_BIST_EN'] == ['0']
            port(f'ram{i}', p['A_ADDR']+p['A_REN']+p['A_MEN']+p['A_WEN'])
    assert not macros
    inputs = [q for v in ports.values() if v['direction']=='input' for q in v['bits']]
    assert len(set(inputs)) == len(inputs) == 3462 + 7*16 + 19
    assert all(type(q) is int for q in inputs)

    # A drained, unowned B needs no equal memory contents across the copies.
    for n, qs in [('idle_bits', sum((bits('bank[1].'+k) for k in
            ('busy', 'fifo.tx_used', 'fifo.rx_used', 'fifo.stopped','mode','waiting')), [])),
            ('b_pins', [bits(k+'[1]')[0] for k in ('drive','enable','dedicated')])]:
        port(n+'_q', qs)
        port(n+'_d', [future[q] for q in qs])

    # Export current and next values by the actual Q-bit identities.
    for k in ('armed_a live image backup counts pinmap paused ui_meta ui_sync ui_prev '
              'u_meta u_sync u_sample u_prev bank[1].consumers route[1] link.lane '
              'link.state link.prev_cs link.prev_stb link.bit_index link.word_index '
              'link.shift link.pending_lane link.sample_due link.dout link.read_crc').split():
        n = k.split('.')[-1].split('[')[0]
        port(n+'_q', bits(k))
        port(n+'_d', [future[q] for q in bits(k)])
    for i in PEERS:
        qs = bits(f'bank[{i}].mode')[:2] + bits(f'bank[{i}].waiting')
        port(f'event{i}_q', qs)
        port(f'event{i}_d', [future[q] for q in qs])
    for k in 'flip rollback tag age mismatch check_due updating update_ok'.split():
        port('see_'+k, bits('link.'+k))
    port('b_drained', bits('drained')[1:2])
    port('b_owned', bits('owned')[1:2])
    port('launch', bits('bank[0].host_start'))
    port('a_busy', bits('bank[0].busy'))
    return ports


def miter(ports):
    def decl(k):
        return f'[{len(ports[k]["bits"])-1}:0]'
    tied = ('common',) + tuple(f'dout{i}' for i in PEERS)
    args = [f'input {decl(k)} {k}' for k in tied]
    rows = []
    for side in ('l','r'):
        conn = []
        for name,v in ports.items():
            signal = {'clk':"1'b0", 'ena':"1'b1", 'rst_n':"1'b1"}.get(name)
            if signal is None:
                signal = side+'_'+name
                if v['direction'] == 'input':
                    if name in tied:
                        signal = name
                    else:
                        args.append(f'input {decl(name)} {signal}')
                else:
                    rows.append(f'(* keep *) wire {decl(name)} {signal};')
            conn.append(f'.{name}({signal})')
        rows.append(f'step {side}('+', '.join(conn)+');')
    return ('module pair('+', '.join(args)+');\n'+'\n'.join(rows)+'\n'
            +(HERE/'property.svh').read_text()+'\nendmodule\n')


def yosys(work, label, script, logs):
    dst = logs/(label+'.log')
    with dst.open('xb') as f:
        rc = sp.run(['yosys','-p',script],cwd=work,stdout=f,stderr=sp.STDOUT,timeout=180).returncode
    txt = dst.read_text()
    if rc:
        print(txt[-1600:])
        sys.exit(f'{label}: Yosys exited {rc}')
    return txt


def run(label, files, logs):
    with TemporaryDirectory() as tmp:
        w = Path(tmp)
        for k,s in files.items():
            (w/(k+'.v')).write_text(s)
        (w/'sram.v').write_bytes((HERE/'sram.v').read_bytes())
        yosys(w,label+'-read',f'read_verilog -sv *.v; hierarchy -check -top {TOP}; '
              'proc; flatten; memory_map; opt_clean; dffunmap; opt_clean; check -assert; write_json flat.json',logs)
        mod = json.loads((w/'flat.json').read_bytes())['modules'][TOP]
        ports = cut(mod)
        (w/'step.json').write_text(json.dumps({'modules':{'step':mod}}))
        (w/'pair.sv').write_text(miter(ports))
        script = ('read_json step.json; read_verilog -sv pair.sv; hierarchy -check -top pair; '
                  'proc; flatten; opt -full -keepdc; check -assert; ')
        sat = 'sat -timeout 55 -enable_undef -set-def-inputs '
        names = ('ok idle_pre idle_ok env pin_ok step_ok inv_ok pad_ok mem_ok control_ok r_state_q r_state_d '
                 'r_shift_q r_word_index_q r_prev_cs_q r_ui_prev_q r_image_q r_image_d '
                 'r_backup_q r_backup_d r_see_flip r_see_rollback r_dout_d l_uio_oe r_uio_oe '
                 'l_launch r_launch r_ram0 l_ram0 r_ram1 r_see_mismatch r_bit_index_q r_read_crc_q')
        show = ' '.join('-show '+n for n in names.split())
        cmds = []
        if label == 'original':
            cmds.extend([sat+'-set event_pre 1 -prove event_next 1 -verify',
                         sat+'-set env 1 -prove ok 1 '+show+' -verify',
                         sat+'-set env 1 -set idle_pre 1 -prove idle_ok 1 '+show+' -verify'])
            for goal in COVERS:
                cmds.append(sat+'-set env 1 -set pair_start 1 -set '+goal+' 1 '+show)
        else:
            goal, fault = CASES[label]
            cmds.append(sat+f'-set env 1 -set pair_start 1 -set {goal} 1 '
                        +show+' -show '+fault+' -prove ok 1 -falsify')
        result = yosys(w,label,script+'; '.join(cmds),logs)
        if label == 'original':
            assert result.count(unit.SUCCESS)==3 and result.count(unit.WITNESS)==len(COVERS)
        else:
            assert result.count(unit.FAILURE)==1
            assert any(line.split()==['\\'+fault,'1','1','1'] for line in result.splitlines()), fault
        if label == 'original':
            print('PROVED event preservation, peer isolation and management, idle B')
            print('COVER', *COVERS, flush=True)
        else:
            print('COUNTEREXAMPLE',label,goal,fault,flush=True)


CASES = {
    'install_spill': ('install','bank_diff'), 'rollback_alias': ('rollback','bank_diff'),
    'sram_alias': ('write_b','write_a'), 'oe_release': ('write_driving','release_a'),
    'global_inhibit': ('install_launch','lost_start'),
}
COVERS = ['write_driving', 'tag_ok', 'tag_bad', 'install_launch', 'rollback', 'refused']


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--logs', type=Path, help='retain raw SAT output in a fresh directory')
    p.add_argument('--only', choices=['original', *CASES])
    a = p.parse_args()
    with TemporaryDirectory() as tmp:
        logs = a.logs or Path(tmp)
        logs.mkdir(parents=True, exist_ok=True)
        assert CASES.keys() == MUTANTS.keys()
        for label in ([a.only] if a.only else ['original', *CASES]):
            files = unit.frozen()
            if label != 'original':
                name, old, new = MUTANTS[label]
                key = Path(name).stem
                assert files[key].count(old) == 1
                files[key] = files[key].replace(old, new)
            run(label, files, logs)
