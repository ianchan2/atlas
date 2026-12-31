"""Independent map-0 Retry ledger pin observer. No firmware or simulator imports."""

SLOT = 4608


def crc(data):
    """Remainder of x^8 times the message, modulo x^8+x^2+x+1 over GF(2)."""
    x = int.from_bytes(data, "big") << 8
    while x >= 256:
        x ^= 0x107 << (x.bit_length() - 9)
    return x


def _read(line, start, period):
    return sum(line[start + period * (i + 1) + period // 2] << i for i in range(8))


def _level(t, start, period, stride, data, bad_stop=-1):
    if t < start:
        return 1
    index, cell = divmod((t - start) // period, stride)
    if index >= len(data) or cell > 9:
        return 1
    framed = (int(index != bad_stop) << 9) | (data[index] << 1)
    return (framed >> cell) & 1


def check(trials, stim, pins):
    """Both traces begin at the first trigger. Raise AssertionError on any mismatch."""
    if not trials or len(stim) != SLOT * len(trials) or len(stim) != len(pins):
        raise AssertionError(("trace lengths", len(trials), len(stim), len(pins)))
    receipt, lost, rows = 0, None, []
    for j, v in enumerate(trials):
        base, period, bad = j * SLOT, v["bit_ticks"], v["bad_stop_byte"]
        wanted = bytes.fromhex(v["wire_hex"])
        if (period not in (31, 32, 33) or not -1 <= bad < len(wanted)
                or not 3 <= len(wanted) <= 8):
            raise ValueError(v)
        inputs = stim[base:base + SLOT]
        outputs = pins[base:base + SLOT]
        rx = [w >> 12 & 1 for w in inputs]          # UI4
        tx = [int(not (w & 0x100)) for w in outputs]  # low drive or pull-up
        wire = bytes(_read(rx, 64 + 12 * period * i, period) for i in range(len(wanted)))
        c_start = 64 + 12 * period * (len(wire) - 1)
        n, sequence, checksum = wire[0], wire[-2], wire[-1]
        reason = None
        if bad >= 0:
            reason = "stop"
        elif n != len(wire) - 3 or not 1 <= n <= 4:
            reason = "length"
        elif sequence > 1:
            reason = "sequence"
        elif crc(wire[:-1]) != checksum:
            reason = "crc"

        decision, target, reply, latency = "reject", b"", None, None
        if reason is None:
            decision = "retry" if sequence == receipt >> 7 else "new"
            if decision == "new":
                receipt = (sequence << 7) | ((receipt ^ checksum) & 127)
            target = bytes([receipt, crc(bytes([receipt]))])
            # Locate the first output drive, then enforce every cell at that origin.
            first = tx.index(0) if 0 in tx else SLOT
            latency = first - c_start
        else:
            first = SLOT

        for t, (w, p) in enumerate(zip(inputs, outputs)):
            data = _level(t, 64, period, 12, wanted, bad)
            # 90 MHz, enabled, reset released, CS high, STB low, UI3, UI4, pull-up.
            expected = 0x70401 | (int(t >= 24) << 11) | (data << 12)
            drive = 1 - _level(t, first, 32, 11, target)
            error = None
            if not 0 <= w <= 0x7FFFF or w & 0x71D01 != expected:
                error = f"stimulus {w:05x} expected {expected:05x} under 71d01"
            elif not 0 <= p <= 0xFFFFFF or p & 0x0E0000 != 0x020000:
                error = f"A dedicated outputs {p:06x}"
            elif p & 0x101 == 0x101:
                error = "UIO0 driven high"
            elif latency is not None and t == min(first, c_start + 480) and not 340 <= latency <= 480:
                error = "missing or late reply" if latency > 480 else f"early reply {latency}"
            elif (p >> 8 & 1) != drive:
                error = f"OE0 {1 - drive}, expected {drive} ({reason or decision})"
            if error:
                raise AssertionError(f"{v['id']} tick {t}, trace offset {base + t}: {error}")

        if target:
            reply = bytes(_read(tx, first + k, 32) for k in (0, 352))
            if reply != target:
                raise AssertionError((v["id"], "decoded reply", reply, target))
        if lost and (decision != "retry" or (wire, reply) != lost[1:]):
            raise AssertionError((v["id"], "missing exact retry of", lost[0]))
        rows.append(dict(id=v["id"], wire_hex=wire.hex(" "), decision=decision,
                         rejection=reason, latency=latency, receipt=receipt,
                         reply_hex=reply.hex(" ") if reply else None,
                         ignore_reply=v["ignore_reply"], retry_of=lost[0] if lost else None))
        lost = (v["id"], wire, reply) if v["ignore_reply"] else None
        if lost and not reply:
            raise AssertionError((v["id"], "cannot lose a rejected reply"))
    if lost:
        raise AssertionError((lost[0], "no retry"))
    return rows
