"""Post-trial controls, run from cold. For the offline check pass vectors.json."""
import json
from pathlib import Path
import sys


def _crc(data):
    c = 0
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = ((c << 1) ^ (7 if c & 128 else 0)) & 255
    return c


def _valid(v):
    w = bytes.fromhex(v["wire_hex"])
    return (v["bad_stop_byte"] < 0 and 1 <= w[0] <= 4 and len(w) == w[0] + 3
            and w[-2] < 2 and _crc(w[:-1]) == w[-1])


def extra(trials):
    """Repeat sealed order with a receipt probe after every reject, then new data."""
    out, last = [], None
    for v in trials:
        out.append(dict(v, id="repeat-" + v["id"]))
        if _valid(v):
            last = v
        elif last is None or last["ignore_reply"]:
            raise ValueError("Expected a previous acknowledged request")
        else:
            out.append(dict(last, id="after-" + v["id"]))
    # The last accepted sequence in the sealed transcript is 0. Alternate
    # thereafter. Cover all lengths at other rates and include C=00 and FF.
    for i, (period, hex_data) in enumerate((
            (32, "de"), (33, "ff c1"), (31, "00 00 00"), (31, "55 aa 00 ff"),
            (33, "c6"), (32, "00 2a"), (32, "81 7e 80"), (33, "f0 0f ff 01"))):
        data = bytes.fromhex(hex_data)
        body = bytes([len(data)]) + data + bytes([1 - i % 2])
        message = body + bytes([_crc(body)])
        out.append(dict(id="fresh-" + str(i + 1), bit_ticks=period,
                        wire_hex=message.hex(" ").upper(), bad_stop_byte=-1,
                        ignore_reply=False))
    return out


def storage(trials):
    """Change C immediately after each new request while keeping the sequence."""
    table = {v['id']: v for v in trials}
    return [dict(table[k], ignore_reply=False, id=f"store-{i}-{k}")
            for i, k in enumerate('adgomaorpdro')]


def _model(rows, fault=None, omit=None):
    # The hypothetical fault updates state on exactly one invalid request
    # while still suppressing its reply.
    state, replies = 0, {}
    for v in rows:
        w = bytes.fromhex(v["wire_hex"])
        valid = _valid(v)
        prior = state
        if (valid or v["id"] == fault) and w[-2] != state >> 7:
            state = (w[-2] << 7) | ((state ^ w[-1]) & 127)
        replies[v["id"]] = bytes([state, _crc([state])]).hex() if valid else "-"
        if v["id"] == omit:
            state = prior
    return replies


def _test(trials):
    assert _crc(b"123456789") == 0xf4
    # Losing the first write is invisible if an identical retry immediately repairs it.
    assert _model(trials) == _model(trials, omit='a')
    pairs = storage(trials)
    intact = _model(pairs)
    for first, second in zip(pairs[::2], pairs[1::2]):
        i, j = first['id'], second['id']
        missing = _model(pairs, omit=i)
        assert intact[i] == intact[j] == missing[i] and missing[j] != intact[j]
        print(j, intact[j], 'vs lost write', missing[j])
    rows = extra(trials)
    expected = _model(rows)
    assert len(rows) == len(expected) == 34
    assert [k for k in expected if k.startswith("after-")] == [
        "after-" + k for k in "cehijkln"]
    for k, clean, damaged in (("e", "dc1a", "f4c2"), ("k", "2fcd", "49f8"),
                              ("l", "2fcd", "49f8")):
        assert _model(trials, k) == _model(trials)
        changed = _model(rows, "repeat-" + k)
        first = next(i for i in expected if expected[i] != changed[i])
        assert (first, expected[first], changed[first]) == ("after-" + k, clean, damaged)
        print(first, clean, "vs premature update", damaged)


if __name__ == "__main__":
    _test(json.loads(Path(sys.argv[1]).read_bytes()))
