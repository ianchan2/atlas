"""Observers on B. No request data or scheduled start time is shared with B."""


def reset_odd():
    return ['RESET_CODEC','LDX 128','POLY_HI_X','CRC_HI_X']


def read_odd(step, bit):
    # Take each bit at its center and fold it into a one-bit remainder.
    p = []
    for j in range(8):
        p += ['TAKE IN LSB 1','X_RX','CRCP 7']
        if j != 7:
            p += [f'DELAY {step-3}']
    return p+['X_CRC_HI',f'JXZ low{bit}',f'DELAY {step-5}','TEST IN HIGH 1',
              f'JMP end{bit}', f'low{bit}:',f'DELAY {step-6}','TEST IN LOW 1',
              'DELAY 2',f'end{bit}:']


def scan_code():
    # The second half of each active-low symbol reproduces the data bit.
    return reset_odd()+['WAIT IN LOW 8','DELAY 109','TEST IN LOW 220','TEST IN HIGH 220',
                       'DELAY 220']+read_odd(440,0)+['DELAY 437','TEST IN HIGH 1']


def position():
    p = []
    for i in range(3):
        if i:
            p += ['NEXT']
        p += reset_odd()+['WAIT IN LOW 64','DELAY 311'] + read_odd(208,i)
        p += ['DELAY 205','TEST IN HIGH 1']
    return p


def byte(period,match=None,initial=False):
    p = [f'WAIT IN LOW {192 if initial else 8}', f'DELAY {period//2-1}',
         f'TEST IN LOW {period}']
    if match is None:
        p += [f'TAKE IN LSB {period}'] * 8
    else:
        p += [f'TEST IN {(match>>i)&1} {period}' for i in range(8)]
    return p+['TEST IN HIGH 1']


def disc_position():
    p = byte(208,initial=True)+['NEXT']+byte(208)+['NEXT']+byte(208)
    p += ['X_RX','XORI 13','JXZ short']
    p += ['NEXT']+byte(208)+['NEXT']+byte(208)+['NEXT']+byte(208)
    return p+['JMP done','short:','NEXT','NEXT','NEXT','done:']


def arcade():
    # The header controls the number of bytes between the mask and checksum.
    p = byte(104,224,True)+byte(104,0)+byte(104)
    p += byte(104,1)+byte(104,1)+byte(104,0)
    p += ['J1 short','NEXT','CALL field']+byte(104,0)
    p += ['JMP finish','short:','NEXT','CALL field','finish:','NEXT','CALL field',
          'JMP done','field:']
    p += byte(104)+['X_RX','XORI 208','JXZ escaped','RET','escaped:']
    return p+byte(104)+['X_RX','ADDI 1','RX_X','RET','done:']


def report(t):
    return t['expected']


def padded(t):
    return (t['expected']+b'\r').ljust(6,b'\0')


def summary(t):
    mask=t['expected'][0]
    n=len(t['expected'])+4
    return bytes([n,mask,(n+2+mask)&255])


def attach(c):
    specs={
        'IBM PCjr keyboard': (scan_code,report,'B recovers the scan code and checks parity.'),
        'DEC VSXXX prompt reply': (position,report,'B checks stop and odd parity on all three bytes.'),
        'Pioneer Level III CAV queries': (disc_position,padded,'B returns the digits and terminator with zero padding.'),
        'JAMMA JVS switch poll': (arcade,summary,'B removes escapes and returns length, first mask and checksum for comparison.')}
    if c['name'] in specs:
        p,expected,scope=specs[c['name']]
        c.update(listener='\n'.join(p()+['HALT'])+'\n',listen_expect=expected,listen_scope=scope)
