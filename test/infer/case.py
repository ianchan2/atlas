# SPDX-License-Identifier: Apache-2.0
"""Teach from clean edges, run the assembled words, check saved Draw evidence."""
import argparse
import gzip
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from calibrate import capture
from teach import Ambiguous, Inconsistent, LANES, firmware, infer
from predict import MemoryBench, predict

DRAW = HERE.parent / 'draw'
spec = importlib.util.spec_from_file_location('draw_case', DRAW / 'case.py')
draw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(draw)

# Six separate two-shot lessons. Even if all five random Draw values overlap
# different pairs, at least one lesson has no byte in common with the test.
PAIRS = [(0x41+j, 0x83+2*j) for j in range(6)]


def refuse(error, rows):
    try:
        infer(rows)
    except error:
        return
    raise AssertionError(f'expected {error.__name__}')


def check_clean(p, rows):
    """Cross-check the independent calibration source after inference."""
    def edges(levels):
        old = True
        result = []
        for tick, high in enumerate(levels):
            if old != high:
                result.append(tick)
                old = high
        return result

    last = 0
    for row in rows:
        start, x = row['request'][0], row['x']
        b = draw.Bench(60)
        b.tick(start + 2560)
        # Use Draw's A masks and zero jitter. No request bits are supplied
        # by the learner, and no generated edges flow back into it.
        draw.request(b, 0, start, p, x, x ^ p['check'], bytes([2]*16))
        reply = bytearray(b'\xf2\0\0')*len(b)
        draw.reference(reply, 0, start, p, x ^ last ^ p['salt'])
        assert row['request'] == edges(bool(v & (8 << 8)) for v in b.stim)
        assert row['reply'] == edges(bool(v & 2) for v in reply[::3])
        last = x


def evaluate_profile(p):
    # Only integer stimulus and edge lists cross this boundary. Infer each
    # session separately before consulting the evaluator or its hidden bytes.
    lessons = [capture(p, pair) for pair in PAIRS]
    results = [infer(rows) for rows in lessons]
    assert all(q == p for q in results)
    rows = lessons[0]
    check_clean(p, rows)
    refuse(Ambiguous, rows[:1])
    refuse(Inconsistent, [rows[0], dict(rows[1], reply=[])])
    bad_edge = list(rows[1]['reply'])
    bad_edge[-1] += 1
    refuse(Inconsistent, [rows[0], dict(rows[1], reply=bad_edge)])
    return results[0]


def controls():
    rows = json.loads((HERE / 'example.json').read_bytes())
    p = infer(rows)
    assert rows == capture(p, PAIRS[0])
    refuse(Ambiguous, json.loads((HERE / 'ambiguous.json').read_bytes()))
    refuse(Inconsistent, json.loads((HERE / 'inconsistent.json').read_bytes()))
    refuse(Ambiguous, capture(p, [0, 255]))
    refuse(Ambiguous, capture(p, PAIRS[0], errors=(0, 1)))
    refuse(Inconsistent, list(reversed(rows)))
    refuse(ValueError, [dict(rows[0], T=p['T']), rows[1]])
    refuse(ValueError, [dict(rows[0], x=True), rows[1]])
    assert infer(capture(p, [0x41, 0x21, 0x83], errors=(1,))) == p


def sparse_schedule(folder, group):
    # Local adapter for Draw's schedule. Full Bench is used again for group 0.
    bench = MemoryBench(60)

    def create(mhz):
        assert mhz == 60
        return bench

    original = draw.Bench
    try:
        draw.Bench = create
        trial = draw.schedule(folder, draw.SEED, group)
    finally:
        draw.Bench = original
    return bench, trial


def verify_first(folder, bench, predicted, frames, image, digest):
    trial = draw.schedule(folder, draw.SEED, 0)
    assert bench.calls == json.loads((folder / 'calls.json').read_bytes())['calls']
    saved = gzip.decompress((DRAW / 'pins.bin.gz').read_bytes())
    assert predicted == saved
    assert draw.check(folder, saved, trial, controls=True) == digest

    # Change lane A's first XORI (check byte) in the image. A different boot
    # echo alone is insufficient. Require a difference on the peer wire.
    broken = bytearray(image)
    pc = next(k for k in range(6, 518, 2) if image[k] == 0xc2)
    broken[pc+1] ^= 1
    wrong, _, _ = predict(broken, bench.stim, frames)
    assert any((a ^ b) & 2 for a, b in zip(saved[::3], wrong[::3]))


def replay(folder, group, digest, out):
    profiles = [draw.profile(draw.SEED, group, i) for i in range(6)]
    learned = {lane: evaluate_profile(p) for lane, p in zip(LANES, profiles)}
    source, (image, _) = firmware(learned)
    bench, trial = sparse_schedule(folder, group)
    gold, _, _, finishes = trial
    assert source == (folder / 'boot.asm').read_text()
    assert image.hex() == bench.calls[0]['image']
    frames = [(c['first'], c['close'], c.get('frame')) for c in bench.calls]
    raw, ends, seen = predict(image, bench.stim, frames)
    assert ends == finishes
    assert all(any(values.isdisjoint(pair) for pair in PAIRS) for values in seen)
    assert len(ends) == 48 and len(frames) == 145
    assert sha256(raw).hexdigest() == digest, group
    if group == 0:
        verify_first(folder, bench, raw, frames, image, digest)
        if out:
            out.mkdir()
            for lane, p in zip(LANES, profiles):
                text = json.dumps(capture(p, PAIRS[0]), indent=2)
                (out / (lane + '.json')).write_text(text+'\n')
            (out / 'boot.asm').write_text(source)
            (out / 'boot.bin').write_bytes(image)
    raw[::3] = raw[::3].translate(bytes(x & 254 for x in range(256)))
    assert raw == gold
    keys = {tuple(sorted(p.items())) for p in learned.values()}
    return keys, sum(values.isdisjoint(PAIRS[0]) for values in seen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, help='new directory for six lessons and group 0 firmware')
    args = parser.parse_args()
    controls()
    digests = (DRAW / 'traces.txt').read_text().splitlines()
    assert len(digests) == draw.N == 192
    profiles = set()
    disjoint = 0
    with tempfile.TemporaryDirectory() as tmp:
        for group, digest in enumerate(digests):
            keys, count = replay(Path(tmp), group, digest, args.out)
            profiles.update(keys)
            disjoint += count
    assert len(profiles) == 1152
    print('1152 profiles, 6 separate two-request lessons each, exact assembly and image')
    print('First lesson edges independently verified against Draw on all 1152 profiles')
    print(disjoint, 'profiles with disjoint first lesson, all 1152 have a disjoint lesson')
    print('1152 singletons ambiguous, 1152 missing replies and 1152 shifted edges rejected')
    print('9216 jobs, terminal times match Draw predictions, 192 saved pin digests match')
    print('Group 0 saved pins and host receipts replayed, wrong check changes lane A')


if __name__ == '__main__':
    main()
