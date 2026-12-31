# SPDX-License-Identifier: Apache-2.0
"""Private FE05/FE06 framing. Caller verifies physical readback and owns reset.
Session recovery follows tools/host.py from the archived three-lane control.
"""
from typing import NamedTuple, Optional, Union

# Physical bit owners in ascending index, H = host. Local pin indices
# follow ascending physical bit within each group. F local U0/1 = UIO3/5.
OWNERS = {
    5: ("HHHAABDC", "HAAABECD", "AEDDBBCC"),
    6: ("HHHAABDC", "HAAABECD", "AEDFBFCC"),
}


def _profile(lanes):
    if type(lanes) is not int or lanes not in OWNERS:
        raise ValueError("expected FE05 or FE06")
    return lanes


def masks(lanes):
    """Return tuples (IN_MASK, OUT_MASK, U_MASK) in lane order."""
    return tuple(tuple((1 << group.count(ch)) - 1 for group in OWNERS[lanes])
                 for ch in "ABCDEF"[:_profile(lanes)])


DEPTHS = {5: (64, 32, 64, 64, 32), 6: (32, 16, 64, 16, 16, 32)}


def image(banks, counts):
    """Pack after assembly. Reject high targets and CALL without a return slot."""
    data = _raw_image(banks, counts)
    for lane, (bank, depth) in enumerate(zip(banks, DEPTHS[len(banks)])):
        for pc, word in enumerate(bank):
            op = word >> 12
            if op in (8, 9, 11) and (word & 63) >= depth:
                raise ValueError(f"{chr(65+lane)}[{pc}] target outside {depth}-word bank")
            if op == 9 and pc == depth-1:
                raise ValueError(f"{chr(65+lane)}[{pc}] CALL has no return slot")
    return data


def _raw_image(banks, counts):
    """Build an image. Validate shape only. Each bank starts at PC0."""
    lanes = _profile(len(banks))
    if len(counts) != lanes or any(type(n) is not int or not 1 <= n <= 8 for n in counts):
        raise ValueError("one count 1..8 per lane")
    header = sum(n << (28 - 4*i) for i, n in enumerate(counts))
    raw = bytearray([0xfe, lanes]) + header.to_bytes(4, "big")
    for bank, depth in zip(banks, DEPTHS[lanes]):
        if not 1 <= len(bank) <= depth:
            raise ValueError(f"expected 1..{depth} words")
        for w in bank:
            if type(w) is not int or not 0 <= w <= 65535:
                raise ValueError("expected a 16-bit instruction")
            raw.extend(w.to_bytes(2, "big"))
        raw.extend(b"\xff\xff" * (depth - len(bank)))
    return bytes(raw)


def unpack(raw):
    if not isinstance(raw, bytes) or len(raw) < 6 or raw[0] != 0xfe:
        raise ValueError("expected an FE05/FE06 byte image")
    lanes = _profile(raw[1])
    if len(raw) != 6 + 2 * sum(DEPTHS[lanes]):
        raise ValueError("wrong image length")
    fields = int.from_bytes(raw[2:6], "big")
    counts = tuple((fields >> (28 - 4*i)) & 15 for i in range(lanes))
    if any(not 1 <= n <= 8 for n in counts) or fields & ((1 << (32 - 4*lanes)) - 1):
        raise ValueError("invalid count or tail")
    banks = []
    start = 6
    for depth in DEPTHS[lanes]:
        end = start + 2*depth
        banks.append(tuple(int.from_bytes(raw[j:j+2], "big") for j in range(start, end, 2)))
        start = end
    return tuple(banks), counts


def boot(banks, counts):
    """One uninterrupted select. DOUT must equal raw on the complement pass."""
    raw = image(banks, counts)
    return raw + bytes(b ^ 255 for b in raw) + b"\x5a\xd0"


class Reply(NamedTuple):
    phase: int
    ready: bool
    valid: bool
    fault: bool
    data: int


class Echo(NamedTuple):
    phase: int
    lane: int
    setting: int


class Result(NamedTuple):
    status: str
    pushed: Optional[bool]
    popped: Optional[bool]
    reply: Optional[Union[Reply, Echo]]


UNKNOWN = Result("unknown", None, None, None)


def _protect(word):
    return word | ((bin(word).count("1") & 1) << 9)


def _lane(lane, lanes):
    if type(lane) is not int or not 0 <= lane < _profile(lanes):
        raise ValueError("lane outside profile")


def command(lane=0, *, push=None, pop=False, lanes=6):
    """Encode a queue request or a read-only probe. Width 18, MSB first."""
    _lane(lane, lanes)
    if type(pop) is not bool:
        raise ValueError("expected boolean pop")
    word = (lane << 15) | (pop << 13) | 1
    if push is not None:
        if type(push) is not int or not 0 <= push <= 255:
            raise ValueError("push must be a byte")
        word |= 0x4000 | (push << 1)
    return _protect(word)


def configure(lane, setting, *, lanes=6):
    """Set DLYREG to 1 + setting clocks when permitted."""
    _lane(lane, lanes)
    if type(setting) is not int or not 0 <= setting < 512:
        raise ValueError("expected delay setting 0..511")
    return _protect((lane << 15) | 0x0801 | ((setting >> 8) << 10) | ((setting & 255) << 1))


def _even(word):
    return type(word) is int and 0 <= word < 1 << 18 and bin(word).count("1") % 2 == 0


def valid_command(word, *, lanes=6):
    """Check framing. CFG permission is a separate hardware condition."""
    return (_even(word) and word >> 15 < _profile(lanes) and word & 0x1001 == 1
            and (word & 0x0c00 == 0 or word & 0x6800 == 0x0800))


def decode(word):
    if not _even(word) or word & 0x39001:
        raise ValueError("invalid status framing or parity")
    if not word & 0x400 and word & 0x3fe:
        raise ValueError("empty result has fault or data set")
    return Reply(word >> 14, bool(word & 0x800), bool(word & 0x400),
                 bool(word & 0x200), (word >> 1) & 255)


def decode_echo(word, *, lanes=6):
    if not _even(word) or word & 0x38001 != 1:
        raise ValueError("invalid echo framing or parity")
    lane = (word >> 10) & 7
    _lane(lane, lanes)
    return Echo(word >> 14, lane, (word >> 1) & 511)


class Host:
    """One unresolved transaction globally. Use from_image for DLYREG guards."""

    def __init__(self, lanes):
        self.lanes = _profile(lanes)
        self.phase = 0
        self.pending = None
        self._state = "idle"
        self._cfg_ack = False
        self._unconfigured = set()

    @classmethod
    def from_image(cls, image):
        """Create only after verified GO, exact readback and positive receipt."""
        banks, _ = unpack(image)
        host = cls(len(banks))
        host._unconfigured = {i for i, bank in enumerate(banks) if 0xc0d0 in bank}
        return host

    def _begin(self, word):
        if self._state != "idle":
            raise RuntimeError("unresolved request or lost session")
        self._cfg_ack = False
        self.pending = word
        self._state = "sent"
        return word

    def send(self, lane, *, push=None, pop=False):
        if push is None and not pop:
            raise ValueError("request a push or pop")
        word = command(lane, push=push, pop=pop, lanes=self.lanes)
        if push is not None and lane in self._unconfigured:
            raise RuntimeError("verify lane delay before pushing payload")
        return self._begin(word)

    def configure(self, lane, setting):
        """Begin a delay write. A later probe must verify the new echo."""
        return self._begin(configure(lane, setting, lanes=self.lanes))

    def lost_session(self):
        """Permanently block this instance. Keep the unresolved word for review."""
        self._state = "lost"
        return UNKNOWN

    def probe(self, *, same_session):
        """Verify a delay or recover a receipt under uninterrupted ownership."""
        if self._state not in ("unknown", "verify"):
            raise RuntimeError("no recoverable request")
        if same_session is not True:
            self.lost_session()
            raise RuntimeError("session uncertain, reconcile externally")
        self._state = "probing"
        return command(lanes=self.lanes)

    def receive(self, word, ack):
        """Supply the delayed reply and separate tail receipt, or None for loss."""
        if self._state not in ("sent", "probing"):
            raise RuntimeError("no frame awaiting receipt")
        probing = self._state == "probing"
        self._state = "unknown"
        if type(ack) not in (int, bool) or ack != 1:
            return UNKNOWN
        request = self.pending
        config = bool(request & 0x0800)
        if config and not probing:
            # A positive receipt requires a phase change, even if the direct
            # reply or a subsequent probe is damaged.
            self._cfg_ack = True
        try:
            reply = decode_echo(word, lanes=self.lanes) if type(word) is int and word & 1 else decode(word)
        except ValueError:
            return UNKNOWN
        if not probing:
            if reply.phase != self.phase:
                return self.lost_session()
            if config:
                # The direct response is the old cache, even on success.
                self._state = "verify"
                return Result("verify", None, None, None)
        elif reply.phase == self.phase:
            if self._cfg_ack:
                return self.lost_session()
            # The cached result belongs to a previous request.
            self.pending = None
            self._state = "idle"
            return Result("not_committed", False, False, None)

        if config != isinstance(reply, Echo):
            return self.lost_session()
        if config and configure(reply.lane, reply.setting, lanes=self.lanes) != request:
            return self.lost_session()
        self.pending = None
        self._state = "idle"
        self.phase ^= 1  # An acknowledged ordinary refusal also retires a mutation.
        if config:
            self._unconfigured.discard(reply.lane)
            return Result("configured", False, False, reply)
        want_push, want_pop = bool(request & 0x4000), bool(request & 0x2000)
        pushed, popped = want_push and reply.ready, want_pop and reply.valid
        if not pushed and not popped:
            status = "refused"
        elif (pushed, popped) == (want_push, want_pop):
            status = "accepted"
        else:
            status = "partial"
        return Result(status, pushed, popped, reply)
