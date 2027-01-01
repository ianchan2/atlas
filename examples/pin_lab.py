# SPDX-License-Identifier: Apache-2.0
"""Cold-load a pulse or mode-0 SPI image through the RTL wrapper pins."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fixture import Bench, asm, host, receive
from examples.extensions import run


def simulate(out, binary, kit):
    if kit:
        kit = kit.resolve(strict=True)
        run.verify(kit, {k: v for k, v in run.PROFILE['models'].items() if 'sg13cmos5l_sram/' in k})
        return run.simulate('rtl', out, kit, binary, out/'stim.txt')
    rtl = [ROOT/name for name in run.PROFILE['files'] if name.startswith('src/')]
    cmd = [binary/'iverilog', '-g2012', '-DFUNCTIONAL', '-s', 'cold', '-o', 'sim',
           ROOT/'examples/lab_memory.sv', *rtl, ROOT/'test/pins.sv']
    work = out/'rtl'
    work.mkdir()
    shutil.copyfile(out/'stim.txt', work/'stim.txt')
    env = dict(os.environ, TMPDIR=str(work))
    if (binary.parent/'lib').is_dir():
        env['OSS_CAD_HOME'] = str(binary.parent)
    subprocess.run(cmd, cwd=work, env=env, check=True)
    subprocess.run([binary/'vvp', '-N', './sim'], cwd=work, env=env, check=True)
    return work/'out.hex'


def bits(byte, order):
    word = f'{byte:08b}'
    return word if order == 'msb' else word[::-1]


def check(out, trace, push, pulse, order, half):
    run.headers(out, trace)
    sent, got = receive(out, trace)
    assert sent['tx_granted'] and got['rx_granted'] and not got['error']
    print(f"PUSH grant at {sent['tick']}, POP grant at {got['tick']}, returned {got['byte']:02X}")
    samples = [int(line, 16) for line in trace.read_bytes().splitlines()]
    # Job launch is one clock after PUSH ACK. First issue is two clocks later.
    start = push + (3 if pulse else 4 + half)
    for t, sample in enumerate(samples):
        d = t - start
        pins = 0xf2  # idle dedicated outputs, ignoring the serial reply
        if pulse:
            if 0 <= d < pulse:
                pins |= 4
        else:
            if 0 <= d < 17*half:
                pins &= ~2
                pins |= (d // half % 2) << 2
            if 1 <= d < 18*half:
                bit = min(7, (d-1) // (2*half))
                pins |= int(bits(0xb2, order)[bit]) << 3
        if sample & 0xfeffff != pins << 16:
            raise ValueError(f'tick {t}: expected UO/OE/data {pins:02x}0000, saw {sample & 0xfeffff:06x} (UO0 masked)')
    if pulse:
        print(f'UO2 high [{start}, {start+pulse})')
    else:
        rises = [t for t in range(1, len(samples)) if samples[t] & (4<<16) and not samples[t-1] & (4<<16)]
        wire = ''.join(str(samples[t-1] >> 19 & 1) for t in rises)
        print(f'CS low [{start}, {start+17*half}), SCK rises {rises}, MOSI {wire}')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('file', type=Path, help='.asm source, 3078-byte image or 6158-byte boot stream')
    cli.add_argument('out', type=Path, help='new directory outside the checkout')
    test = cli.add_mutually_exclusive_group(required=True)
    test.add_argument('--pulse', type=int, choices=(9, 10), help='expected UO2 high clocks at 90 MHz')
    test.add_argument('--spi', choices=('msb', 'lsb'), help='expected SPI bit order at 60 MHz')
    cli.add_argument('--half', type=int, choices=(12, 15), help='SPI half period in core clocks')
    cli.add_argument('--bin', type=Path, help='directory containing iverilog and vvp')
    cli.add_argument('--kit', type=Path, help='use the pinned IHP SRAM models from libs.ref')
    a = cli.parse_args()
    if bool(a.spi) != bool(a.half):
        cli.error('use --spi and --half together')
    compiler = shutil.which('iverilog')
    binary = a.bin or (Path(compiler).parent if compiler else None)
    if not binary or not all((binary/name).is_file() for name in ('iverilog', 'vvp')):
        cli.error('put iverilog and vvp on PATH or give their directory with --bin')
    data = asm.assemble(a.file.read_text()) if a.file.suffix == ".asm" else a.file.read_bytes()
    image = data[:host.SIZE]
    boot = host.boot_stream(image)
    if data not in (image, boot):
        cli.error('expected a load image or its complete, correct boot stream')
    out = a.out.resolve()
    if out.exists():
        cli.error(f'choose a new output directory, {out} already exists')
    out.mkdir(parents=True)
    b = Bench(90 if a.pulse else 60)
    close = b.boot(image)
    push = b.cmd(host.transaction('A', tx=0xaa if a.pulse else 0xb2))
    b.tick(340)
    if a.spi:
        # Script the peer on UIO0 two clocks into each bit cell.
        for i, bit in enumerate(bits(0x69, a.spi)):
            b.overlay(push+6+(2*i+1)*a.half, 2*a.half, pad_mask=1, outside=int(bit))
    b.cmd(host.transaction('A', pop=True), byte=0xaa if a.pulse else 0x69)
    b.tick(12, enable=False, rst_n=False)
    b.save(out)
    (out/'image.bin').write_bytes(image)
    (out/'load.boot').write_bytes(boot)
    print(f'Fresh RTL, {"IHP" if a.kit else "lab"} SRAM, tag {boot[-2:].hex()}', flush=True)
    trace = simulate(out, binary.resolve(), a.kit)
    check(out, trace, push, a.pulse, a.spi, a.half)
    print(f'PASS {len(b)} clocks, {len(image)} echoed bytes, boot ACK at {close}')


if __name__ == '__main__':
    main()
