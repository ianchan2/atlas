"""Two cold boots and one live update through the public Atlas pins."""
from itertools import groupby
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2]), str(HERE)]
from fixture import Bench, asm, host
from observe import inspect

if not __debug__:
    raise SystemExit("Assertions required")


def firmware():
    src = (HERE / "boot.asm").read_text()
    new = src[:src.index(".lane F")] + (HERE / "new-F.asm").read_text()
    image, _ = asm.compile_source(src)
    update, _ = asm.compile_source(new)
    bank = host.extract_bank("F", image, update)
    assert image[:6].hex() == "6ad811111100"
    assert image[1030:1542] == b"\x00\x00" + b"\xff"*510
    assert image[1542:1546].hex() == "41000000"
    assert image[:-512] == update[:-512] and bank != image[-512:]
    return image, bank


def schedule():
    image, bank = firmware()
    b = Bench(90)

    def send(name, frame, snapshot=None, ack=True):
        close = b.cmd(frame, ack=ack, snapshot=snapshot)
        b.calls[-1]["name"] = name
        return close

    def status(name, lane, value):
        send(name + "_query", host.diagnostic(lane))
        send(name, host.transaction(lane), value)

    def low(t):
        # Force the peer low across the whole D issue interval, then release.
        b.overlay(t-4, 15, ui_mask=1 << 6)

    def pop(name, lane, value):
        return send(name, host.transaction(lane, pop=True), value)

    link = host.route("D", "C")
    detach = host.route("D")
    clear = host.service("D", 9)
    discard = host.service("D", 10)
    push = host.transaction("C", 0)
    pause = host.debug("D", "pause")
    step = host.debug("D", "step")
    resume = host.debug("D", "resume")

    # No other lane is active or holding data during these six frames.
    b.boot(image)
    send("link", link)
    low(send("trigger", push, 0x800))
    pop("fault", "D", 0x604)
    send("detach_blocked", detach, ack=False)
    send("clear_blocked", clear, ack=False)
    send("purge_blocked", discard, ack=False)
    status("stopped", "D", 0x803)
    pop("drained_error", "D", 0)
    send("direct_blocked", host.transaction("D", 0), 0, False)
    send("paused", pause)
    send("step_blocked", step, ack=False)
    send("resumed", resume)
    send("page_blocked", host.page("D", 1), ack=False)
    send("source_page_blocked", host.page("C", 0), ack=False)
    send("run_E", host.transaction("E", 0x5A), 0x800)
    status("E_busy", "E", 0x00C)
    status("still_stopped", "D", 0x803)
    pop("E_echo", "E", 0xCB4)

    # Deliberate stress only. A blocked consumer does not close source ingress.
    for i in range(17):
        send(f"backlog_{i+1}", push, 0x800 if i == 0 else 0xC00 if i < 16 else 0x400)
    send("reserved_pop", host.transaction("C", pop=True), 0x400, False)
    pop("no_forward", "D", 0)
    status("before_reset", "D", 0x803)

    # Discard the synthetic backlog with a complete cold restart.
    b.boot(image)
    status("reloaded", "D", 0x003)
    pop("C_empty", "C", 0x800)
    send("relink", link)
    send("retry", push, 0x800)
    pop("delivered", "D", 0xC00)
    send("detach", detach)

    # D alone. Park two jobs, single-step the first into the identical fault.
    send("pause_alone", pause)
    for i in (1, 2):
        send(f"queue_{i}", host.transaction("D", i), 0x800)
    low(send("fault_step", step))
    pop("alone_fault", "D", 0x604)
    send("queued_clear_blocked", clear, ack=False)
    send("discard", discard)
    status("after_discard", "D", 0x803)
    send("clear", clear)
    status("after_clear", "D", 0x003)
    send("resume_alone", resume)
    pop("purged_empty", "D", 0x800)
    send("fresh", host.transaction("D", 3), 0x800)
    pop("fresh_ok", "D", 0xC00)

    # D page 1 reports rejection as ordinary data. Leave the route in place.
    send("status_page", host.page("D", 1))
    send("status_link", link)
    low(send("reject", push, 0x800))
    pop("ordinary_02", "D", 0xC04)
    send("accept", push, 0x800)
    pop("ordinary_00", "D", 0xC00)
    status("healthy", "D", 0x003)
    send("status_detach", detach)

    # Concurrent controls. Same falling edges and same program words on A/B.
    send("old_F", host.transaction("F", 0x96), 0x800)
    pop("old_reply", "F", 0xD2C)
    send("pause_F", host.debug("F", "pause"))
    send("source_A", host.service("A", 1))
    send("sink_B", host.service("B", 5))
    start = len(b)
    b.replace("F", bank)
    assert len(b) - start == 32928
    for i in range(20):
        b.overlay(start + 300 + 1601*i, 24, ui_mask=0x28)

    status("flipped", "F", 0x035)
    status("overrun", "A", 0x380)
    status("local", "B", 0x0C1)
    send("stop_A", host.service("A", 8))
    send("stop_B", host.service("B", 8))
    status("pending", "A", 0x300)
    send("release_blocked", host.service("A", 0), ack=False)
    send("local_pop_blocked", host.transaction("B", pop=True), 0x800, False)
    send("release_B", host.service("B", 0))
    pop("B_empty", "B", 0x800)
    # The observer derives each byte from the input pins and cold ACK.
    for i in range(17):
        pop(f"drain_{i+1}", "A", None)
    pop("A_empty", "A", 0x800)
    status("sticky", "A", 0x200)
    send("release_A", host.service("A", 0))
    status("released", "A", 0)
    send("retire", host.retire("F"))
    status("retired", "F", 0x015)
    send("resume_F", host.debug("F", "resume"))
    send("new_F", host.transaction("F", 0x96), 0x800)
    pop("new_reply", "F", 0xCD2)
    b.tick(12, enable=False, rst_n=False)
    return b, {"image.bin": image, "F.bin": bank}


def check_inputs(folder, b, files):
    for name, data in files.items():
        assert (folder / name).read_bytes() == data, name
    calls = json.dumps(dict(clocks=len(b), calls=b.calls), indent=2).encode()
    assert (folder / "calls.json").read_bytes() == calls, "schedule"
    with (folder / "stim.txt").open("rb") as stream:
        for word, run in groupby(b.stim):
            assert stream.readline() == f"{sum(1 for _ in run)} {word:05x}\n".encode(), "stimulus"
        assert not stream.read(), "extra stimulus"


def main():
    if (len(sys.argv), sys.argv[1:2]) not in ((3, ["make"]), (4, ["check"])):
        raise SystemExit("case.py make NEW_DIR | case.py check DIR TRACE")
    folder = Path(sys.argv[2])
    b, files = schedule()
    if sys.argv[1] == "make":
        folder.mkdir()
        for name, data in files.items():
            (folder / name).write_bytes(data)
        b.save(folder)
        print(len(b), "ticks")
    else:
        check_inputs(folder, b, files)
        inspect(b, Path(sys.argv[3]))


if __name__ == "__main__":
    main()
