"""Reproduce a changed leading host-response bit that bypassed the payload parser."""
import gzip
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'examples/extensions'))
from run import HERE, headers, invoke

with tempfile.TemporaryDirectory() as tmp:
    stim = Path(tmp)/'input'
    view = Path(tmp)/'out.hex'
    folder = HERE/'usb_ep0'
    invoke(folder, 'make', stim)
    data = bytearray(gzip.decompress((folder/'capture/pins.hex.gz').read_bytes()))
    view.write_bytes(data)
    headers(stim, view)
    i = 7*197118 + 1
    data[i] = ord(format(int(chr(data[i]),16)^1, 'x'))
    view.write_bytes(data)
    try:
        headers(stim, view)
    except ValueError as e:
        assert str(e) == 'nonzero host prefix at tick 197118'
        print('Rejected', e)
    else:
        raise AssertionError('missed UO0 mutation')
