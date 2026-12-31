"""Draw a static copy of the three critical windows for Markdown readers."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from record import capture
import json

BASE=Path(__file__).resolve().parents[1]
COLORS=['#225c8e','#007466','#ac4e26','#70448c','#9c325b','#65711f']
TITLES=['Control','Bad stop bit on B','New command on A']
SIGNALS=['SPI · MISO','UART · reply','I²C · clock','Direction','Manchester','MDIO · clock']


def render(cases, compact=False):
    width, label, pitch, panel = (440, 132, 102, 94) if compact else (960, 178, 259, 236)
    titles = ['Control', 'Bad stop', 'SPI bit'] if compact else TITLES
    signals = ['SPI', 'UART', 'I²C', 'Direction', 'Manchester', 'MDIO'] if compact else SIGNALS
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="367" viewBox="0 0 {width} 367" role="img" aria-labelledby="t d">',
           '<title id="t">Six transitions at tick 214342</title>',
           '<desc id="d">Compare the same interval under three inputs. A bad UART stop bit suppresses only B. Changing one bit of the SPI command changes the response on A.</desc>',
           f'<rect width="{width}" height="367" fill="#f6f9f8"/>',
           '<style>text{font:16px -apple-system,BlinkMacSystemFont,Arial,sans-serif;fill:#172f43}.head{font-weight:bold}.mono{font:14px monospace;fill:#4d6879}</style>']
    for i, name in enumerate(signals):
        y=96+40*i
        svg.append(f'<text class="head" x="{10 if compact else 20}" y="{y}" style="fill:{COLORS[i]}">{"ABCDEF"[i]}</text>')
        svg.append(f'<text x="{29 if compact else 47}" y="{y}">{name}</text>')
    for j, row in enumerate(cases[:3]):
        base = label + pitch*j
        center = base + panel//2
        edge = row['cursor'] - row['start']
        assert edge == 360
        stamp = ('' if compact else 't = ') + format(row['cursor'], ',')
        svg.append(f'<text x="{center}" y="28" class="head" text-anchor="middle">{titles[j]}</text>')
        svg.append(f'<text x="{center}" y="50" class="mono" text-anchor="middle">{stamp}</text>')
        svg.append(f'<rect x="{base}" y="63" width="{panel}" height="253" fill="#fff" stroke="#d5e3e0"/>')
        svg.append(f'<rect x="{center-2}" y="64" width="4" height="251" fill="#e4c6a1"/>')
        for i, trace in enumerate(row['wave'].values()):
            origin = 90 + i*40
            def level(v):
                return origin + 10 - 20*v
            bit=trace[0]
            path=f'M{base} {level(bit)}'
            at_edge=bit
            for tick in trace[1:]:
                bit=1-bit
                if tick <= edge:
                    at_edge=bit
                path+=f'H{base+panel*tick/720:.2f}V{level(bit)}'
            path+=f'H{base+panel}'
            svg.append(f'<path d="{path}" fill="none" stroke="{COLORS[i]}" stroke-width="2.2"/>')
            if edge in trace[1:]:
                svg.append(f'<circle cx="{center}" cy="{origin}" r="4" fill="{COLORS[i]}"/>')
            else:
                assert i=={1:1,2:0}[j]
                svg.append(f'<circle cx="{center}" cy="{level(at_edge)}" r="5" fill="white" stroke="{COLORS[i]}" stroke-width="2"/>')
        if compact:
            svg.append(f'<text x="{center}" y="343" class="mono" text-anchor="middle">±4 µs</text>')
        else:
            for px, text in [(4,'−4 µs'),(114,'0'),(188,'+4 µs')]:
                svg.append(f'<text x="{base+px}" y="343" class="mono">{text}</text>')
    svg.append('<text x="20" y="343" class="mono">90 MHz</text>')
    return '\n'.join(svg+['</svg>',''])


if __name__=='__main__':
    target=BASE/'docs/simultaneous.svg'
    target.write_text(render(json.loads(capture())))
