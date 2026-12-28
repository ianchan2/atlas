# SPDX-License-Identifier: Apache-2.0
"""A636 resident codec. The caller supplies physical framing and session continuity."""
from typing import NamedTuple, Optional, Union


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


def command(lane=0, *, push=None, pop=False):
    """Encode one command, or a read-only probe when neither action is set."""
    if type(lane) is not int or not 0 <= lane < 3 or type(pop) is not bool:
        raise ValueError("expected lane 0..2 and boolean pop")
    word = (lane << 14) | (pop << 12) | 1
    if push is not None:
        if type(push) is not int or not 0 <= push <= 255:
            raise ValueError("push must be a byte")
        word |= 0x2000 | (push << 1)
    return _protect(word)


def configure(lane, setting):
    """Set DLYREG duration to 1 + setting clocks. Bit 9 is reserved for parity."""
    if type(lane) is not int or not 0 <= lane < 3:
        raise ValueError("expected lane 0..2")
    if type(setting) is not int or not 0 <= setting < 512:
        raise ValueError("expected delay setting 0..511")
    return _protect((lane << 14) | 0x0801 | ((setting >> 8) << 10) | ((setting & 255) << 1))


def _even(word):
    return type(word) is int and 0 <= word <= 0xffff and bin(word).count("1") % 2 == 0


def valid_command(word):
    """Check command framing and parity, independent of a queue grant."""
    if not _even(word) or word >> 14 == 3 or not word & 1:
        return False
    return word & 0x0c00 == 0 or word & 0x3800 == 0x0800


def decode(word):
    """Decode a frozen status only. Host.receive also checks phase and receipt."""
    if not _even(word) or word & 0xc001:
        raise ValueError("invalid reply framing or parity")
    if not word & 0x400 and word & 0x3fe:
        raise ValueError("empty result has fault or data set")
    return Reply(word >> 13, bool(word & 0x800), bool(word & 0x400),
                 bool(word & 0x200), (word >> 1) & 255)


def decode_echo(word):
    """Decode a tagged delay echo, independent of the outstanding request."""
    if not _even(word) or word & 0xc001 != 1 or word & 0x0c00 == 0x0c00:
        raise ValueError("invalid delay echo framing, parity or lane")
    return Echo(word >> 13, (word >> 10) & 3, (word >> 1) & 511)


class Host:
    """One outstanding request across all lanes after a verified fresh GO."""

    def __init__(self):
        self.phase = 0
        self.pending = None
        self._state = "idle"
        self._cfg_ack = False

        self._unconfigured = set()

    @classmethod
    def from_image(cls, image):
        """After verified GO, guard pushes to banks containing any DLYREG."""
        if not isinstance(image, bytes) or len(image) != 388 or image[:2] != b"\xa6\x36":
            raise ValueError("expected a 388-byte A636 image")
        counts = int.from_bytes(image[2:4], "big")
        if counts & 15 or any(not 1 <= ((counts >> b) & 15) <= 8 for b in (4, 8, 12)):
            raise ValueError("invalid job lengths")
        host = cls()
        for lane in range(3):
            first = 4 + lane * 128
            if any(image[i:i+2] == b"\xc0\xd0" for i in range(first, first+128, 2)):
                host._unconfigured.add(lane)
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
        word = command(lane, push=push, pop=pop)
        if push is not None and lane in self._unconfigured:
            raise RuntimeError("verify lane delay before pushing payload")
        return self._begin(word)

    def configure(self, lane, setting):
        """Begin a delay write. A later probe must verify the new echo."""
        return self._begin(configure(lane, setting))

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
        return command()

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
            reply = decode_echo(word) if type(word) is int and word & 1 else decode(word)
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
        if config and configure(reply.lane, reply.setting) != request:
            return self.lost_session()
        self.pending = None
        self._state = "idle"
        self.phase ^= 1  # An acknowledged ordinary refusal also retires a mutation.
        if config:
            self._unconfigured.discard(reply.lane)
            return Result("configured", False, False, reply)
        want_push, want_pop = bool(request & 0x2000), bool(request & 0x1000)
        pushed, popped = want_push and reply.ready, want_pop and reply.valid
        if not pushed and not popped:
            status = "refused"
        elif (pushed, popped) == (want_push, want_pop):
            status = "accepted"
        else:
            status = "partial"
        return Result(status, pushed, popped, reply)
