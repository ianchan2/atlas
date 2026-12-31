"""Independent UART receiver on B. A physical wire in the bench joins UO1 to UI5.

The receiver knows its slot format, but neither the payload nor the first
start time. It waits for the start of each character. Every receive byte
travels through the normal queue and host POP path.
"""
def receiver(layout, variable, bit, parity, break_min, mark_min, stops):
    code=[]
    stop_check=[f'TEST IN HIGH {bit}']*(stops-1)+['TEST IN HIGH 1']
    if break_min:
        code+=['WAIT IN LOW 256',f'DELAY {break_min-2}','TEST IN LOW 1',
               'WAIT IN HIGH 16',f'DELAY {mark_min-2}','TEST IN HIGH 1']
    left=layout.count(variable)
    for field in layout:
        code+=['WAIT IN LOW 256']
        if parity and field is not variable:
            code += [f'DELAY {10*bit+bit//2-1}'] + stop_check
            continue
        code+=[f'DELAY {bit+bit//2-1}']
        if field is variable:
            left-=1
            code += [f'TAKE IN LSB {bit}']*7
            if parity:
                code += [f'TAKE IN LSB {bit-1}','NEXT',f'TAKE IN MSB {bit}']
            else:
                code += [f'TAKE IN LSB {bit}']
        else:
            for j in range(8):
                code += [f"TEST IN {('LOW','HIGH')[(field>>j)&1]} {bit}"]
        code+=stop_check
        if field is variable and left:
            code+=['NEXT']
    return '\n'.join(code+['HALT'])

def model(c,t,signal):
    from firmware import image,predict
    outcomes=[]
    for delay in [96,101,163]:
        waveform=[1]*delay+list(signal)
        inputs=[(i,v) for i,v in enumerate(waveform) if i and v!=waveform[i-1]]
        count=min(len(waveform)+20,65500)
        expected=c['listen_expect'](t)
        aux=dict(input=[a for a in inputs if a[0]<count],ticks=count,tx=bytes(len(expected)),rx=expected)
        other=dict(asm=c['listener'],trials=[aux])
        mem=image({'A':other})[1]
        predict(other,aux,mem)
        if 'first_stop' not in c:
            try:predict(other,dict(aux,input=[]),mem)
            except ValueError as e:
                why=e.args[0]
                if why in ('input test fault','poll timeout'):outcomes.append(why)
                elif isinstance(why,tuple) and why[0]=='result':outcomes.append('changed result')
                else:raise
            else:raise ValueError('missing peer went unnoticed '+c['name'])
            continue
        # Drive each stop low through its midpoint without changing the data.
        for stop in range(c['stop_count']):
            k=delay+c['first_stop']+stop*c['bit_period']
            wrong=list(waveform)
            wrong[k]=0
            mutated=dict(aux,input=[(i,v) for i,v in enumerate(wrong) if i and v!=wrong[i-1]])
            try:
                predict(other,mutated,mem)
            except ValueError as exc:
                if str(exc)!='input test fault':raise
            else:raise ValueError('receiver accepted a missing stop')
        outcomes.append('stop test fault')
    return outcomes
