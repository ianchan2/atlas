"""Offline predictions and fabricated checker controls only. No measured delays."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extend import CLOCKS, EXT, digest, reference, segments
from edges import _high_ps
from pairs import compare


def synthetic(pins, clears):
    lines = []
    state = b'f20000'
    for tick, pin in enumerate(pins.splitlines()):
        if pin != state:
            lines.append(f'{tick} 3000 '.encode()+pin+b'\n')
            state = pin
        if tick in clears:
            lines.append(f'{tick} {_high_ps(tick,90)+2433} f20000\n'.encode())
            state = b'f20000'
    return b''.join(lines)


class Controls(unittest.TestCase):
    def test_schedule(self):
        for name, ticks in CLOCKS.items():
            case = EXT/name
            ref = json.loads((case/'capture/receipt.json').read_bytes())
            pins = gzip.decompress((case/'capture/pins.hex.gz').read_bytes())
            with tempfile.TemporaryDirectory() as d:
                folder = Path(d)/'input'
                subprocess.run([sys.executable,'-IB',case/'case.py','make',folder], check=True)
                assert digest(folder/'stim.txt') == ref['inputs']['stim.txt']
                stim = (folder/'stim.txt').read_bytes()
            clears, late = reference(name,pins,stim)
            changed = [i for i,(a,b) in enumerate(zip(pins,late)) if a != b]
            self.assertEqual(changed, [7*t+1 for t in clears])
            with self.assertRaises(AssertionError):
                reference(name,pins,stim.replace(b'12 4fcff',b'11 4fcff',1))
            raw = synthetic(pins,clears)
            sections = segments(raw,pins,clears,2433)
            self.assertEqual(ticks-11,sum(r['checked_ticks'] for r in sections))
            if name == 'switch':
                decision = json.loads((case/'capture/decision.txt').read_bytes())
                for pair in decision['pins']['pairs'].values():
                    report = compare(raw,pair['starts'],pair['ticks'],0xfeffff)
                    self.assertEqual(report['max_delta_ps'],0)
            for t in clears:
                edge = f'{t} {_high_ps(t,90)+2433} f20000\n'.encode()
                self.assertIn(edge,raw)
                bad = (b'', edge+edge, f'{t} 6000 f20000\n'.encode(),
                       edge+f'{t+12} 50 f30000\n{t+12} 53 f20000\n'.encode())
                for wrong in bad:
                    with self.subTest(case=name,tick=t,wrong=wrong):
                        with self.assertRaises((ValueError,AssertionError)):
                            segments(raw.replace(edge,wrong), pins, clears,2433)

    def test_compare(self):
        raw = b'11 2000 f00000\n12 2000 f20000\n15 2025 f00000\n16 2000 f20000\n'
        d = compare(raw, (11,15),2,0xfeffff)
        self.assertEqual((d['transitions'],d['different'],d['max_delta_ps']), (2,1,25))
        with self.assertRaises(AssertionError):
            compare(raw.replace(b'15 2025 f0',b'15 2025 f4'), (11,15), 2,0xfeffff)


if __name__ == '__main__':
    unittest.main()
