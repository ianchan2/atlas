"""Guard the frozen anthology predictor for the lane A pulse tutorial."""
from pathlib import Path
from struct import unpack_from

if __package__:
    from . import firmware
else:
    import firmware
import atlas_host as host


def check_loops(code):
    """Reject control flow that could reuse a cancelled loop in the old model.

    Explore both outcomes of conditional jumps. Track the saved return PC
    because a shared routine may have many callers. A loop can itself be
    inside a call, so its initial link is unknown.
    """
    returns = {pc + 1 for pc, ins in code.items() if ins[0] == "CALL"}
    for end, ins in code.items():
        if ins[0] != "LOOP":
            continue
        start = ins[2]
        pending = [(start, None, False)]
        seen = set()
        while pending:
            state = pending.pop()
            if state in seen:
                continue
            seen.add(state)
            pc, link, cancelled = state
            if pc == end:
                if cancelled:
                    raise ValueError(f"A[{end}] LOOP re-entry after a jump out "
                                     "needs an RTL test")
                continue
            op, *args = code.get(pc, ("HALT",))
            if op == "HALT":
                continue
            if op == "CALL":
                pending.append((args[0], pc + 1, cancelled))
            elif op == "RET":
                for dest in returns if link is None else (link,):
                    pending.append((dest, None, cancelled))
            else:
                if op in firmware.asm.BRANCH:
                    leaves = not start <= args[0] <= end
                    pending.append((args[0], link, cancelled or leaves))
                if op == "LOOP":
                    pending.append((args[1], link, cancelled))
                if op != "JMP":
                    pending.append((pc + 1, link, cancelled))


def predict(c, t, mem):
    """Predict from A[0]. Check both CAP inputs across A, even on unused pages."""
    if len(mem) != host.SIZE or mem[:2] != host.PROFILE.to_bytes(2, "big"):
        raise ValueError("expected a 3,078-byte 6AD8 assembler image")
    count = mem[2] >> 4
    if not 1 <= count <= 8 or len(t["tx"]) != count or len(t.get("rx", bytes(count))) != count:
        raise ValueError(f"A requires {count} input and result bytes for a complete job")
    # The original model reads only the trigger line. It cannot sample a
    # second line. Check assembled selectors so aliases and numbers agree.
    code = {}
    for pc, word in enumerate(unpack_from(">256H", mem, 6)):
        if word == firmware.asm.PAD:
            continue
        code[pc] = firmware.asm.decode(word)
        op, *args = code[pc]
        if op == "CAP":
            trigger, _, sample, _, _ = args
            if trigger != 0 or sample != 0:
                raise ValueError(
                    f"A[{pc}] CAP needs UI3 for both trigger and sample in this model "
                    f"(got selectors {trigger} and {sample})"
                )
    check_loops(code)
    return firmware.predict(c, t, mem)


def save_boot(image, destination):
    """Create a new file, then compare the complete stream after closing it."""
    boot = host.boot_stream(image)
    path = Path(destination)
    with path.open("xb") as output:
        output.write(boot)
    if path.read_bytes() != boot:
        raise OSError(f"boot file verification failed for {path}")
    return boot
