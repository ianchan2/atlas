"""Tiny generated streams only. Running this does not open any layout files."""
from struct import pack
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import TOP, compare


def rec(tag, payload=b''):
    payload += bytes(len(payload) % 2)
    return pack('>HH', 4+len(payload), tag) + payload


def date(n):
    return pack('>12H', *((2026,12,31,0,0,n)*2))


def cell(name, body, stamp=0):
    return rec(0x0502,date(stamp)) + rec(0x0606,name.encode()) + body + rec(0x0700)


def ref(x=0, flip=0, prop=b'test', target=b'one'):
    return (rec(0x0a00) + rec(0x1206,target) + rec(0x1a01,pack('>H',flip)) +
            rec(0x1003,pack('>ii',x,3)) + rec(0x2b02,pack('>H',1)) +
            rec(0x2c06,prop) + rec(0x1100))


def shape(width=1):
    return (rec(0x0800) + rec(0x0d02,pack('>H',1)) + rec(0x0e02,pack('>H',0)) +
            rec(0x1003,pack('>10i',0,0,width,0,width,1,0,1,0,0)) + rec(0x1100))


A, B = ref(), ref(1)
CHILD = cell('one', shape())
HEADER = rec(0x0002,pack('>H',600))
UNITS = bytes.fromhex('3e4189374bc6a7f03944b82fa09b5a54')


def stream(body=A+A+B, child=CHILD, flip=False, stamp=0, units=UNITS):
    top = cell(TOP,body,stamp)
    return (HEADER + rec(0x0102,date(stamp)) + rec(0x0206,b'lib') + rec(0x0305,units) +
            (top+child if flip else child+top) + rec(0x0400))


BASE = stream()


class Test(unittest.TestCase):
    def test_equality(self):
        self.assertEqual(compare(BASE, BASE)['status'], 'identical')
        r = compare(BASE, stream(stamp=10))
        self.assertEqual(r['status'],'dates_only')
        self.assertEqual(r['changed_structure_dates'],[TOP])
        self.assertEqual(r['candidate']['library_date_hex'], date(10).hex())
        self.assertEqual(r['reference']['structure_date_hex'][TOP],date(0).hex())
        self.assertEqual(compare(BASE, stream(flip=True))['status'],'structure_order_normalized')
        r = compare(BASE,stream(B+A+A,flip=True,stamp=1))
        self.assertFalse(r['same_cell_sequence'])
        self.assertEqual(r['status'],'element_order_normalized')
        self.assertEqual(r['reordered_cell_element_counts'],{TOP:3})
        self.assertFalse(r['differences'])

    def test_mutations(self):
        for bad in [stream(B+B+A),stream(A+B),stream(A+A+B+B),
                    stream(A+B+ref(flip=0x8000)),stream(A+B+ref(prop=b'Test')),
                    stream(A+B+ref(target=b'two')),stream(A+B+ref(x=7)),
                    stream(child=cell('one',shape(2))),stream(child=cell('two',shape())),
                    stream(units=UNITS[::-1]),stream(child=CHILD+cell('two', b''))]:
            r = compare(BASE,bad)
            self.assertEqual(r['status'],'different')
            self.assertTrue(r['differences'])
        counts = compare(BASE,stream(B+B+A))['differences']['element_deltas'][TOP]
        self.assertEqual((counts['missing'],counts['extra']),(1,1))

    def test_invalid(self):
        for bad in [BASE[:-1], BASE+b'!', b'', stream(child=CHILD*2),
                    stream(A[:-4]),stream(A+rec(0x1100)),stream(A+rec(0x9999)),
                    stream(rec(0x0800)+rec(0x1100)),stream(rec(0x0800)+rec(0x1003,b'xx')+rec(0x1100)),
                    stream(A+rec(0x0502,date(1))),stream(rec(0x0800)+rec(0x0102,date(2))),
                    HEADER+rec(0x0102,date(0)[:-2])+BASE[34:],
                    bytes.fromhex('00050002')+BASE[4:],bytes.fromhex('00000002')+BASE[4:]]:
            with self.assertRaises(ValueError):
                compare(BASE,bad)


if __name__ == '__main__':
    unittest.main()
