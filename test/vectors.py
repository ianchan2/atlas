from tools import isa, programs

SETTING = 257
STAMP = tuple(tuple(0x6a00 + 64*bank + i for i in range(64)) for bank in range(4))
RX = [
    ("WAIT", 0, 0, 96), ("DELAY", 259),
    ("TEST", 0, 0, 256), ("DELAY", 265),
    "bit:", ("TAKE", 0, 1, 256), ("DELAY", 264), ("LOOP", 8, "bit"),
    ("TEST", 0, 1, 1), ("HALT",)
]
BODY = [
    ("PIN", 0, 0, 1), ("PIN", 3, 0, 4), ("TEST", 3, 0, 1),
    ("TEST", 4, 1, 1), ("PIN", 4, 0, 4), ("TEST", 4, 0, 1),
    *RX[:-1], ("PIN", 3, 1, 1), ("JMP", "tail")
]
D_ROWS = BODY + [("HALT",)] * (62 - sum(type(row) is tuple for row in BODY)) + [
    "tail:", ("DLYREG",), ("HALT",)
]
D = isa.assemble(D_ROWS, "C")
BANKS = (*programs.banks(), D)
assert len(D) == 64 and D[62:] == (0xc0d0, 0)
assert len({w for b in STAMP for w in b}) == 256
assert STAMP[3][-2:] == (0x6afe, 0x6aff)
