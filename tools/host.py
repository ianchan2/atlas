# SPDX-License-Identifier: Apache-2.0
"""A626 resident codec. The caller supplies physical framing and session continuity."""
from typing import NamedTuple, Optional


class Reply(NamedTuple):
    phase: int
    ready: bool
    valid: bool
    fault: bool
    data: int


class Result(NamedTuple):
    status: str
    pushed: Optional[bool]
    popped: Optional[bool]
    reply: Optional[Reply]


UNKNOWN = Result("unknown", None, None, None)


def command(lane=0, *, push=None, pop=False):
    """Encode one command, or a read-only probe when neither action is set."""
    if type(lane) is not int or not 0 <= lane < 3 or type(pop) is not bool:
        raise ValueError("expected lane 0..2 and boolean pop")
    word = (lane << 14) | (pop << 12) | 1
    if push is not None:
        if type(push) is not int or not 0 <= push <= 255:
            raise ValueError("push must be a byte")
        word |= 0x2000 | (push << 1)
    return word | ((bin(word).count("1") & 1) << 9)


def _even(word):
    return type(word) is int and 0 <= word <= 0xffff and bin(word).count("1") % 2 == 0


def valid_command(word):
    """Check command framing and parity, independent of a queue grant."""
    return _even(word) and word >> 14 < 3 and word & 0x0c01 == 1


def decode(word):
    """Decode a frozen status only. Host.receive also checks phase and receipt."""
    if not _even(word) or word & 0xc001:
        raise ValueError("invalid reply framing or parity")
    if not word & 0x400 and word & 0x3fe:
        raise ValueError("empty result has fault or data set")
    return Reply(word >> 13, bool(word & 0x800), bool(word & 0x400),
                 bool(word & 0x200), (word >> 1) & 255)


class Host:
    """One outstanding request across all lanes after a verified fresh GO."""

    def __init__(self):
        self.phase = 0
        self.pending = None
        self._state = "idle"

    def send(self, lane, *, push=None, pop=False):
        if self._state != "idle":
            raise RuntimeError("unresolved request or lost session")
        if push is None and not pop:
            raise ValueError("request a push or pop")
        self.pending = command(lane, push=push, pop=pop)
        self._state = "sent"
        return self.pending

    def lost_session(self):
        """Permanently block this instance. Keep the unresolved word for review."""
        self._state = "lost"
        return UNKNOWN

    def probe(self, *, same_session):
        """Only after a loss with independent evidence of uninterrupted ownership."""
        if self._state != "unknown":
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
        try:
            reply = decode(word)
        except ValueError:
            return UNKNOWN
        if not probing and reply.phase != self.phase:
            # A framed contradiction defeats the assumed single-owner history.
            return self.lost_session()

        request, self.pending = self.pending, None
        self._state = "idle"
        if probing and reply.phase == self.phase:
            # The cached result belongs to a previous request.
            return Result("not_committed", False, False, None)

        self.phase ^= 1  # Refusal also retires a mutation.
        want_push, want_pop = bool(request & 0x2000), bool(request & 0x1000)
        pushed, popped = want_push and reply.ready, want_pop and reply.valid
        if not pushed and not popped:
            status = "refused"
        elif (pushed, popped) == (want_push, want_pop):
            status = "accepted"
        else:
            status = "partial"
        return Result(status, pushed, popped, reply)
