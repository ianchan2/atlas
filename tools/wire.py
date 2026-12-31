# SPDX-License-Identifier: Apache-2.0
"""Opt-in pin guard and host boot checks for the private wire contract."""
import codec


def check_pins(banks):
    """Check physical pin availability in raw words, ignoring FFFF trap padding.
    All words including unreachable code are checked. Use an assembler first
    for opcode legality, branch range, loop layout and labels.
    """
    masks = codec.masks(len(banks))
    for index, bank in enumerate(banks):
        inp, out, u = masks[index]
        for pc, word in enumerate(bank):
            if type(word) is not int or not 0 <= word <= 65535:
                raise ValueError("expected a 16-bit instruction")
            if word == 0xffff:
                continue
            op, pin, source = word >> 12, (word >> 9) & 7, (word >> 5) & 7
            rw = inp | (u << 3)
            if op in (1, 2):
                good = (out | (u << 3)) & (1 << pin)
            elif op in (3, 4, 5):
                good = rw & (1 << pin)
            elif op == 13:
                good = (u << 3) & (1 << pin)
            elif op == 14:
                mask = (word >> 7) & 15
                good = mask and not mask & ~(u if word & 2048 else out)
            elif op == 15:
                good = ((pin < 3) == (source < 3)
                        and rw & (1 << pin) and rw & (1 << source))
            else:
                continue
            if not good:
                raise ValueError(f"{chr(index+65)}[{pc}] unavailable selector in {word:04X}")


def begin(raw):
    """Serialize LOAD and VERIFY. Keep selected while checking returned bits."""
    codec.unpack(raw)
    return raw + bytes(b ^ 255 for b in raw)


def go(raw, delayed_return):
    """Call after exact MSB-first realignment, before the selected boot timeout."""
    codec.unpack(raw)
    if type(delayed_return) is not bytes or delayed_return != bytes(len(raw)) + raw:
        raise ValueError("deselect, withhold GO and reload")
    return b'\x5a\xd0'


def opened(raw, delayed_go_return, receipt):
    """Caller guarantees go() succeeded, uninterrupted reset and sole host."""
    if (type(delayed_go_return) is not bytes or delayed_go_return != b'\0\0'
            or type(receipt) not in (bool,int) or receipt != 1):
        raise RuntimeError("uncertain session, reconcile externally and reset")
    return codec.Host.from_image(raw)
