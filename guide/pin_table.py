"""Independently regenerate every catalogue plot from the complete simulator pins."""
from collections import defaultdict
import hashlib
import json

import wires


def transitions(line):
    """Store the starting level and the sample number of every change."""
    return [line[0], *(t for t in range(1, len(line)) if line[t] != line[t - 1])]


def reconstruct(directory, files, *, include_idle=False):
    cards = {card['name']: card for card in wires.programs(files)}
    report = json.loads((directory / 'report.json').read_bytes())
    plots = defaultdict(list)
    with (directory / 'out.hex').open('rb') as samples, (directory / 'stim.txt').open('rb') as drivers:
        for image, row in enumerate(report['images']):
            raw = samples.read(7 * row['clocks'])
            assert hashlib.sha256(raw).hexdigest() == row['trace']
            ui = bytearray()
            while len(ui) < row['clocks']:
                rate, count, value = next(drivers).split()
                assert int(rate) == row['rate_MHz']
                ui.extend(bytes([int(value, 16) & 255]) * int(count))
            assert len(ui) == row['clocks']
            for result in row['trials']:
                name = result['name']
                card = cards[name]
                trial = card['trials'][len(plots[name])]
                lane = ord(result['lane']) - ord('A')
                lo, hi = result['start'], result['stop']
                words = [int(s, 16) for s in raw[lo * 7:hi * 7].splitlines()]
                pins = [wires.OUT[lane]] + ([2, 3] if card.get('wide') else [])
                outputs = [bytes((x >> (16 + n)) & 1 for x in words) for n in pins]
                args = outputs if len(outputs) > 1 else outputs + [None, None]
                decoded = card['decode'](*args)
                assert decoded == trial['expected'] and decoded.hex() == result['decoded']
                wave = {f'UO{n}': transitions(signal) for n, signal in zip(pins, outputs)}
                # Keep the same input visible when a comparison trial leaves it high.
                if trial.get('input') or (include_idle and any(t.get('input') for t in card['trials'])):
                    pin = wires.IN[lane]
                    wave[f'UI{pin}'] = transitions([(x >> pin) & 1 for x in ui[lo:hi]])
                plots[name].append(dict(
                    lane=result['lane'], ticks=hi - lo, offset=lo, image=image,
                    rate=row['rate_MHz'], wave=wave, tx=result['tx'], decoded=result['decoded'],
                    rx=trial.get('rx', bytes(len(trial['tx']))).hex(), listener=result.get('receiver')))
        assert not samples.read(1) and not drivers.read(1)
    assert set(cards) == set(plots)
    assert all(len(plots[name]) == len(card['trials']) for name, card in cards.items())
    return plots
