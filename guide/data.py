"""Small cuts from the pin capture for the architecture walkthrough."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import replay


def architecture():
    trial, samples = replay.load()
    peers = replay.peers
    trial.check_f(samples)
    trial.check_peers(samples)
    examples = []
    for index, (frame, expected) in enumerate(trial.jobs):
        launch = frame - 6
        program = "F-new.asm" if index else "F-old.asm"
        words = (ROOT / "docs" / program).read_text().splitlines()[1:]
        source = peers.source(bool(index)).split(".lane F 1\n")[-1].splitlines()
        if words != source:
            raise ValueError(program)
        lines = [samples[launch + tick] for tick in range(45)]
        levels = {}
        for pad in [3, 5]:
            if any(sample & (1 << pad) and sample & (256 << pad) for sample in lines):
                raise ValueError("open drain drove a one")
            levels[str(pad)] = "".join(str(1 - ((v >> (8 + pad)) & 1)) for v in lines)
        if levels["3"] != "1" * 6 + "0" * 37 + "11":
            raise ValueError("frame window")
        observed = int(levels["5"][10:42:4], 2)
        if observed != expected:
            raise ValueError("decoded byte")
        examples.append(dict(start=launch, words=words, data=levels, value=f"{observed:02X}"))
    edges = []
    for lane in range(5):
        row = dict(pin=peers.TRIG[lane], out="UO" + str(peers.OUT[lane]))
        for case in ["quiet", "delayed", "replacement"]:
            base = trial.windows[case] + peers.LEAD
            edge = peers.layout(lane, case == "delayed")[4] - peers.LEAD
            inp = peers.INPUT[lane]
            out = 16 + peers.OUT[lane]
            def rising(t):
                return not ((trial.inputs[t - 1] >> inp) & 1) and (trial.inputs[t] >> inp) & 1
            event = next(t for t in range(base + edge - 8, base + edge) if rising(t))
            if not (samples[base + edge - 1] >> out) & 1 or (samples[base + edge] >> out) & 1:
                raise ValueError("missing edge")
            row[case] = [event - base, edge]
        edges.append(row)
    return json.dumps(dict(jobs=examples, edges=edges), separators=(",", ":"))
