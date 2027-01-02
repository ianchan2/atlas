# SPDX-License-Identifier: Apache-2.0
"""Export an unmodified engine and queue as a two-state AND/inverter network."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INPUTS = ['src/'+n+'.v' for n in ('engine','queue','codec','word_legal')] + ['test/lockstep/lane.sv']
PORTS = '''module lane(input wire clk, clear, push, pop, paused,
    input wire [7:0] data, entry_pc, input wire [3:0] count,
    input wire [6:0] pins, prev_pins, deadline_code, input wire [8:0] cfg,
    input wire cfg_valid, input wire [15:0] instruction);
'''
OBSERVE = '''start stage done fault busy pc dut.issue issue_word dut.tx result working_x
dut.payload dut.bytes_left dut.stamp dout u_data u_oe dut.codec.crc dut.codec.poly
dut.codec.line dut.codec.ones q.tx_used q.staged q.rx_used q.stopped failed_head
available forward_data read_next next_row'''.split() + [f'dut.private_bytes[{i}]' for i in range(8)]


def synth(folder):
    tb = (ROOT/INPUTS[-1]).read_text()
    lane = PORTS + tb[tb.index('    wire start'):tb.index('    // Poison')] + 'endmodule\n'
    lane = lane.replace('    reg [15:0] program_mem [0:255];\n    reg [15:0] instruction;\n','')
    (folder/'lane.v').write_text(lane)
    for name in INPUTS[:-1]:
        (folder/Path(name).name).write_bytes((ROOT/name).read_bytes())
    recipe = '''
read_verilog -sv lane.v engine.v queue.v codec.v word_legal.v
hierarchy -check -top lane
proc
flatten
setattr -set keep 1 w:*
opt
memory
opt
techmap
opt
dffunmap
aigmap
opt_clean
check -assert
write_json network.json
'''
    subprocess.run(['yosys','-q','-p',recipe],check=True,cwd=folder)
    return json.loads((folder/'network.json').read_bytes())['modules']['lane']


def network(mod):
    sources, flops = {}, {}
    names = {'0':0, '1':1, 'x':0}
    ports = {k:v['bits'] for k,v in mod['ports'].items()}
    # Positive and complemented signals occupy consecutive indices.
    def source(x):
        if x not in names:
            names[x] = 2*(len(names)-2)
        return names[x]
    for k,bits in ports.items():
        for b in bits:
            source(b)
    for c in mod['cells'].values():
        typ, con = c['type'], c['connections']
        if typ == '$scopeinfo':
            continue
        if typ == '$_DFF_P_':
            assert con['C'] == ports['clk']
            flops[con['Q'][0]] = con['D'][0]
        else:
            assert typ in ('$_AND_', '$_NOT_')
            sources[con['Y'][0]] = tuple(con[n][0] for n in ('A','B') if n in con)
    order = sorted(flops)
    q = [source(b) for b in order]
    first = q[-1]+2
    nodes = []
    def visit(x):
        if x not in names:
            children = [visit(y) for y in sources[x]]
            if len(children)==1:
                names[x] = children[0]^1
            else:
                names[x] = first+len(nodes)
                nodes.extend(children)
        return names[x]
    d = [visit(flops[b]) for b in order]
    outputs = {k:[visit(b) for b in mod['netnames'][k]['bits']] for k in OBSERVE}
    return dict(inputs={k:[names[b] for b in v] for k,v in ports.items()},
                outputs=outputs, first=first, nodes=nodes, q=q, d=d,
                source={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in INPUTS})


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        obj = network(synth(Path(tmp)))
    print(len(obj['nodes'])//2, 'AND gates,', len(obj['q']), 'registers')
    txt = json.dumps(obj,separators=(',',':'))+'\n'
    if '--check' in sys.argv:
        assert (HERE/'logic.json').read_text()==txt
    else:
        (HERE/'logic.json').write_text(txt)
