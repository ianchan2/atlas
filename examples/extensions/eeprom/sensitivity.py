"""Exercise the EEPROM checker against independent edits to the saved pin trace."""
import gzip
import io
import json
import sys
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import case

# Each row starts from the unedited capture. Toggle one output bit throughout
# [first, end), in zero-based wrapper clocks. The checker never sees this table.
SDA_OE, SDA_OUT, SCL_OE, HOST = 0x2000, 0x20, 0x800, 0x10000
SAME = 'accepted, same summary'
NEW = 'accepted, changed summary'
TRIALS = [
    ('Missing address ACK',       199339, 199493, SDA_OE,  'ACK/NACK'),
    ('High-phase pulse',          199451, 199452, SDA_OE,  'unstable target while SCL high'),
    ('Low-phase pulse',           199362, 199363, SDA_OE,  'SDA glitch'),
    ('Controller driving zero',   198331, 198332, SDA_OE,  'dual drive'),
    ('Pulse at SCL edge',         199425, 199426, SDA_OE,  'SDA changed at SCL edge'),
    ('SDA high while enabled',    199451, 199452, SDA_OUT, 'case.main assertion'),
    ('Spurious SCL enable',       199451, 199452, SCL_OE,  'case.main assertion'),
    ('Idle after STOP',           204085, 204086, SDA_OE,  'unstable target while SCL high'),
    ('Idle outside exchange',     204410, 204411, SDA_OE,  'case.review assertion'),
    ('Read AD changed to ED',     234811, 234961, SDA_OE,  'wire bytes'),
    ('400 kHz ACK one tick later',199339, 199340, SDA_OE,  SAME),
    ('ACK at controller release', 199336, 199339, SDA_OE,  NEW),
    ('400 kHz ACK at fall +54',   199339, 199389, SDA_OE,  NEW),
    ('400 kHz ACK at fall +55',   199339, 199390, SDA_OE,  'late SDA change'),
    ('100 kHz ACK at fall +207',  210957, 211160, SDA_OE,  NEW),
    ('100 kHz ACK at fall +208',  210957, 211161, SDA_OE,  'late SDA change'),
    ('Host UO0 between frames',   199451, 199452, HOST,    SAME),
    ('Host UO0 at ACK strobe',    197577, 197578, HOST,    'fixture.receive assertion'),
]


def invoke(*args):
    original = sys.argv
    try:
        sys.argv = ['case.py', *map(str, args)]
        with redirect_stdout(io.StringIO()) as out:
            case.main()
        return out.getvalue().encode()
    finally:
        sys.argv = original


def check(inputs, trace, summary):
    try:
        result = invoke('check', inputs, trace)
    except ValueError as exc:
        return exc.args[0]
    except AssertionError as exc:
        tb = exc.__traceback__
        while tb.tb_next:
            tb = tb.tb_next
        frame = tb.tb_frame
        return f"{frame.f_globals['__name__']}.{frame.f_code.co_name} assertion"
    return SAME if result == summary else NEW


def run(tmp):
    saved = HERE / 'capture'
    receipt = json.loads((saved / 'receipt.json').read_bytes())
    raw = gzip.decompress((saved / 'pins.hex.gz').read_bytes())
    summary = (saved / 'decision.txt').read_bytes()
    digest = sha256(raw).hexdigest()
    assert digest == receipt['capture']['gate'] == receipt['capture']['rtl']
    assert sha256(summary).hexdigest() == receipt['decision']
    assert len(raw) == 7 * receipt['clocks'] == 7 * 405729
    inputs, trace = tmp / 'inputs', tmp / 'pins.hex'
    invoke('make', inputs)
    assert {p.name: sha256(p.read_bytes()).hexdigest() for p in inputs.iterdir()} == receipt['inputs']
    trace.write_bytes(raw)
    assert invoke('check', inputs, trace) == summary
    print('Baseline verified against both recorded pin hashes, inputs and summary', digest)

    rejected = 0
    hashes = {digest}
    for name, start, end, mask, expected in TRIALS:
        changed = bytearray(raw)
        assert 0 <= start < end <= receipt['clocks']
        for tick in range(start, end):
            offset = 7 * tick
            value = int(raw[offset:offset + 6], 16) ^ mask
            changed[offset:offset + 6] = f'{value:06x}'.encode()
        fingerprint = sha256(changed).hexdigest()
        assert fingerprint not in hashes
        hashes.add(fingerprint)
        trace.write_bytes(changed)
        observed = check(inputs, trace, summary)
        print(f'{name:28} [{start},{end}) {mask:#07x}  {observed}')
        assert observed == expected, (name, observed, expected)
        rejected += observed not in (SAME, NEW)
    assert len(TRIALS) == 18 and rejected == 13
    print('PASS 13 rejected by the checker, 5 accepted. All 18 differ by exact pin hash.')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    with TemporaryDirectory() as folder:
        run(Path(folder))
