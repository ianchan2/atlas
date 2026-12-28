# SPDX-License-Identifier: Apache-2.0
"""Local A636 profile. Assembly rows use counts in ticks (WAIT/CAP in 64s)."""
BRANCH = ("J1", "JMP", "JLAST", "JRXZ", "JXZ")
TARGET = BRANCH + ("CALL", "LOOP")
REG = {0: "PAYLOAD", 1: "NEXT", 16: "TX_RX", 17: "TX_X", 18: "X_RX",
       19: "RX_X", 20: "X_XOR_RX", 0xd0: "DLYREG"}
IMMEDIATE = ("LDX", "XORI", "ANDI", "ADDI")
DRIVE = ("Z", "OD", "PP0", "PP1")
PINS = ("PIN", "SEND", "TAKE", "TEST", "WAIT")
# Widths of the local D input, D output and U banks.
WIDTHS = {"A": (2, 3, 4), "B": (2, 2, 2), "C": (1, 1, 2)}
GO = bytes.fromhex("5AD0")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def decode(word):
    """Decode one word, independent of physical lane and control flow."""
    require(type(word) is int and 0 <= word <= 65535, "expected a 16-bit word")
    op, arg, low = word >> 12, word & 4095, word & 255
    pin, flag = (word >> 9) & 7, (word >> 8) & 1
    if word == 0:
        return ("HALT",)
    if 1 <= op <= 5 and pin < 7:
        return (PINS[op-1], pin, flag, low+1)
    if op == 6:
        return ("DELAY", arg+1)
    if op == 7 and arg < 256:
        return ("BYTE", low)
    if op == 8 and arg >= 256 and low < 64:
        return ("LOOP", (arg >> 8)+1, low)
    if op == 9 and arg < 64:
        return ("CALL", low)
    if word == 0xa000:
        return ("RET",)
    if op == 11 and arg >> 8 < len(BRANCH) and low < 64:
        return (BRANCH[arg >> 8], low)
    if op == 12:
        if arg in REG:
            return (REG[arg],)
        if 1 <= arg >> 8 <= len(IMMEDIATE):
            return (IMMEDIATE[(arg >> 8)-1], low)
    if op == 13 and 3 <= pin <= 6 and word & 127 == 0:
        return ("MODE", pin, DRIVE[(arg >> 7) & 3])
    if op == 14:
        bank, mask, value = (word >> 11) & 1, (word >> 7) & 15, (word >> 3) & 15
        if mask and not value & ~mask and (bank or mask < 8):
            return ("MASK", bank, mask, value, (word & 7)+1)
    if op == 15:
        source = (word >> 5) & 7
        if pin < 7 and source < 7 and (pin < 3) == (source < 3):
            return ("CAP", pin, flag, source, (word >> 4) & 1, (word & 15)+1)
    raise ValueError(f"reserved word 0x{word:04X}")


# Base word and bit position of each operand. All counts encode n-1.
FIELDS = {
    "HALT": (0, ()), "RET": (0xa000, ()),
    "DELAY": (0x6000, (0,)), "BYTE": (0x7000, (0,)),
    "LOOP": (0x8000, (8, 0)), "CALL": (0x9000, (0,)),
    "MODE": (0xd000, (9, 7)), "MASK": (0xe000, (11, 7, 3, 0)),
    "CAP": (0xf000, (9, 8, 5, 4, 0)),
    **{name: (i << 12, (9, 8, 0)) for i, name in enumerate(PINS, 1)},
    **{name: (0xb000 | i << 8, (0,)) for i, name in enumerate(BRANCH)},
    **{name: (0xc000 | i, ()) for i, name in REG.items()},
    **{name: (0xc000 | i << 8, (0,)) for i, name in enumerate(IMMEDIATE, 1)},
}


def encode(name, *args):
    """Reject any request whose encoding aliases different operands."""
    require(isinstance(name, str) and name in FIELDS, f"unknown opcode {name!r}")
    word, positions = FIELDS[name]
    require(len(args) == len(positions), f"{name} expects {len(positions)} operands")
    values = list(args)
    if name == "MODE":
        require(values[1] in DRIVE, f"unknown mode {values[1]!r}")
        values[1] = DRIVE.index(values[1])
    require(all(type(v) is int for v in values), "expected integer operand")
    if name in PINS + ("DELAY", "MASK", "CAP"):
        values[-1] -= 1
    elif name == "LOOP":
        values[0] -= 1
    for value, shift in zip(values, positions):
        word |= value << shift
    require(decode(word) == (name, *args), "operand out of range")
    return word


def check_lane(lane, name, *args):
    inputs, outputs, u = WIDTHS[lane]
    if name == "MASK":
        width = u if args[0] else outputs
        require(args[1] < (1 << width), f"mask exceeds lane {lane} width")
    if name in PINS + ("CAP", "MODE"):
        dedicated = outputs if name in ("PIN", "SEND") else inputs
        for pin in (args[0], args[2]) if name == "CAP" else (args[0],):
            require(pin < dedicated or 3 <= pin < 3+u,
                    f"selector {pin} unavailable for {name} on lane {lane}")


def assemble(rows, lane="A"):
    """Resolve 'label:' declarations and return one unpadded tuple of words."""
    require(lane in WIDTHS, f"unknown lane {lane!r}")
    labels, code = {}, []
    for row in rows:
        if isinstance(row, str):
            label = row[:-1]
            require(row.endswith(":") and label.isidentifier() and label not in labels,
                    f"invalid or duplicate label {row!r}")
            labels[label] = len(code)
        else:
            require(isinstance(row, (tuple, list)) and row, f"bad instruction {row!r}")
            code.append(row)
    require(1 <= len(code) <= 64, f"lane {lane} needs 1..64 words")
    words = []
    for pc, (name, *args) in enumerate(code):
        try:
            if name in TARGET and args and isinstance(args[-1], str):
                require(args[-1] in labels, f"unknown label {args[-1]!r}")
                args[-1] = labels[args[-1]]
            word = encode(name, *args)
            check_lane(lane, name, *args)
            if name in TARGET:
                require(args[-1] < len(code), "jump into padding")
            if name == "LOOP":
                require(args[-1] < pc, "loop target must precede LOOP")
            if name == "CALL":
                require(pc < 63, "CALL has no return address")
            words.append(word)
        except ValueError as exc:
            raise ValueError(f"{lane}[{pc}] {code[pc]!r}: {exc}") from exc
    return tuple(words)


def image(banks, counts):
    """Pack three raw banks in order. Use assemble() for instruction checks."""
    require(len(banks) == len(counts) == 3, "need A, B and C banks and counts")
    require(all(type(n) is int and 1 <= n <= 8 for n in counts), "counts must be 1..8")
    a, b, c = counts
    words = [0xa636, (a << 12) | (b << 8) | (c << 4)]
    for bank in banks:
        require(1 <= len(bank) <= 64, "bank length must be 1..64")
        require(all(type(w) is int and 0 <= w <= 65535 for w in bank), "bad bank word")
        words.extend(bank)
        words.extend([0xffff] * (64-len(bank)))
    return b"".join(w.to_bytes(2, "big") for w in words)


def boot(banks, counts):
    """Offline byte fixture. A host must check readback and pause before GO."""
    source = image(banks, counts)
    return source + bytes(b ^ 255 for b in source) + GO
