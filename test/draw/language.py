"""Compile one changing-format register endpoint for an Atlas 6AD8 lane."""

_PADS = (
    ("A", "UI3", "UO1"),
    ("B", "UI5", "UO4"),
    ("C", "UI7", "UO6"),
    ("D", "UI6", "UO7"),
    ("E", "UIO1", "UO5"),
    ("F", "UIO3", "UIO5"),
)


def lane_source(i, p):
    """Return lane assembly for a profile in the specified domain."""
    lane, request, reply = _PADS[i]
    T, S = p["T"], p["S"]
    read_order = "LSB" if p["lsb_in"] else "MSB"
    send_order = "LSB" if p["lsb_out"] else "MSB"
    latency = 3 if request.startswith("UIO") else 2
    phase = 3 * T // 4 if p["input"] == 2 else T // 2

    # WAIT and TAKE see the same input latency. WAIT advances one tick
    # after the match. Sample the first data cell after both framing cells.
    take = f"TAKE {request} {read_order}"
    code = [
        f".lane {lane} 1",
        f"WAIT {request} LOW 64",
        f"DELAY {2 * T + phase - 1}",
    ]
    code.extend([f"{take} {T}"] * 7)
    # Borrow two ticks from the last value cell to keep x in X and
    # a spare copy in the low codec byte while RX receives c.
    code.extend([f"{take} {T - 2}", "X_RX", "CRC_LO_X"])
    code.extend([f"{take} {T}"] * 7)

    # The final sample issues at t + 17T + phase + latency. Budget one
    # tick for TAKE, four for validation including the taken branch and
    # seven to prepare the reply and restore x for the host and PSTORE.
    remaining = 3 * T + p["gap"] - phase - latency
    code.extend([
        f"{take} 1",
        f"DELAY {remaining - 12}",
        "X_XOR_RX",
        f"XORI {p['check']}",
        "JXZ valid",
        "PLOAD 0",
        "RX_X",
        "HALT",
        "valid:",
        "X_CRC_LO",
        "RX_X",
        "PLOAD 0",
        "X_XOR_RX",
        f"XORI {p['salt']}",
        "TX_X",
        "X_RX",
        f"PIN {reply} LOW {S}",
    ])

    # Launch already selects open drain on F. SEND shifts only TX.
    if p["output"] == 1:
        cell = [
            f"PIN {reply} LOW {S // 4}",
            f"SEND {reply} {send_order} {S // 2}",
            f"PIN {reply} HIGH {S // 4}",
        ]
    else:
        cell = [f"SEND {reply} {send_order} {S}"]
    code.extend(cell * 8)
    code.extend([f"PIN {reply} HIGH 1", "PSTORE 0"])
    return "\n".join(code) + "\n"
