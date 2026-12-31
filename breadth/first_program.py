"""Guard the frozen anthology predictor for the lane A pulse tutorial."""
from pathlib import Path
from struct import unpack_from

if __package__:
    from . import firmware
else:
    import firmware
import atlas_host as host


def predict(c, t, mem):
    """Predict from A[0]. Check both CAP inputs across A, even on unused pages."""
    if len(mem) != host.SIZE or mem[:2] != host.PROFILE.to_bytes(2, "big"):
        raise ValueError("expected a 3,078-byte 6AD8 assembler image")
    # The original model reads only the trigger line. It cannot sample a
    # second line. Check assembled selectors so aliases and numbers agree.
    for pc, word in enumerate(unpack_from(">256H", mem, 6)):
        if word == firmware.asm.PAD:
            continue
        op, *args = firmware.asm.decode(word)
        if op == "CAP":
            trigger, _, sample, _, _ = args
            if trigger != 0 or sample != 0:
                raise ValueError(
                    f"A[{pc}] CAP needs UI3 for both trigger and sample in this model "
                    f"(got selectors {trigger} and {sample})"
                )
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
