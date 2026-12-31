"""Recompile the wrapper twice for each saved regression and protocol experiment."""
from __future__ import annotations

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = ROOT / 'examples/extensions'
EVIDENCE = ROOT / 'evidence'


@dataclass(frozen=True)
class Case:
    name: str
    clocks: int
    stimulus: str
    digest: str
    original: dict | None = None
    extension: bool = False


def cases():
    for name, row in json.loads((EVIDENCE / 'regression.json').read_bytes()).items():
        assert row['gate']
        yield Case(name, row['clocks'], row['stimulus'], row['trace'])
    cold = json.loads((EVIDENCE / 'cold.json').read_bytes())
    count, remainder = divmod(len(gzip.decompress((EVIDENCE / 'cold.hex.gz').read_bytes())), 7)
    assert not remainder
    yield Case('cold', count, cold['stimulus'], cold['capture']['rtl'], cold)
    for program in sorted(EXTENSIONS.glob('*/case.py')):
        record = json.loads((program.parent / 'capture/receipt.json').read_bytes())
        assert record['case'] == program.parent.name
        yield Case(record['case'], record['clocks'], record['inputs']['stim.txt'],
                   record['capture']['rtl'], record, True)


def run(case, output, tools):
    folder = output / case.name
    if case.extension:
        command = [EXTENSIONS / 'run.py', case.name, '--out', folder]
    elif case.name == 'cold':
        command = ['simulate.py', 'cold', folder]
    else:
        command = ['simulate.py', 'suite', folder, '--case', case.name]
    log = output / (case.name + '.log')
    with log.open('xb') as stream:
        result = subprocess.run([sys.executable, '-IB', *command, '--model', 'both', *tools],
                                cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f'{case.name} failed. See {log}')
    receipt = json.loads((folder / 'receipt.json').read_bytes())
    assert receipt['capture'] == {'gate': case.digest, 'rtl': case.digest}, case.name
    if case.original:
        assert receipt == case.original, case.name
    else:
        assert receipt['stimulus'] == case.stimulus, case.name
    assert (folder / 'gate/out.hex').stat().st_size == 7 * case.clocks
    print(f'{case.name:16} {case.clocks:>10,} clocks  {case.digest}', flush=True)
    return case.name, dict(clocks=case.clocks, trace=case.digest, stimulus=case.stimulus)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, help='new directory outside the checkout')
    parser.add_argument('--kit', type=Path, help='IHP libs.ref directory')
    parser.add_argument('--bin', type=Path, help='directory containing iverilog and vvp')
    parser.add_argument('--jobs', type=int, choices=range(1, 5), default=1)
    parser.add_argument('--list', action='store_true', help='show the saved test inventory only')
    args = parser.parse_args()
    selected = sorted(cases(), key=lambda case: -case.clocks)
    assert len({c.digest for c in selected}) == len({c.name for c in selected}) == len(selected)
    for c in selected:
        if c.original:
            assert c.original['capture'] == {'gate': c.digest, 'rtl': c.digest}
    if args.list:
        for c in selected:
            print(f'{c.name:16} {c.clocks:>10,} clocks')
    else:
        if args.out is None or args.kit is None or args.out.resolve().is_relative_to(ROOT):
            parser.error('provide --out outside this checkout and --kit')
        tools = ['--kit', args.kit.resolve(strict=True)]
        if args.bin:
            tools.extend(['--bin', args.bin.resolve(strict=True)])
        output = args.out.resolve()
        output.mkdir(parents=True)
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            checked = dict(pool.map(lambda c: run(c, output, tools), selected))
        (output / 'checked.json').write_text(json.dumps(checked, indent=2) + '\n')
    print(f'{len(selected)} cases, {sum(c.clocks for c in selected):,} clocks per model')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable Python assertions.')
    main()
