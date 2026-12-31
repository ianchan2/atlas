"""Draw a static copy of the three critical windows for Markdown readers."""
from html import escape
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from record import capture
import json

BASE=Path(__file__).resolve().parents[1]
COLORS=['#225c8e','#007466','#ac4e26','#70448c','#9c325b','#65711f']
TITLES=['Control','Bad stop bit on B','New command on A']
SIGNALS=['SPI · MISO','UART · reply','I²C · clock','Direction','Manchester','MDIO · clock']


def render(cases):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="367" viewBox="0 0 960 367" role="img" aria-labelledby="t d">',
           '<title id="t">Six transitions at tick 214342</title>',
           '<desc id="d">Compare the same interval under three inputs. A bad UART stop bit suppresses only B. Changing one bit of the SPI command changes the response on A.</desc>',
           '<rect width="960" height="367" fill="#f6f9f8"/>',
           '<style>text{font:16px -apple-system,BlinkMacSystemFont,Arial,sans-serif;fill:#172f43}.head{font-weight:bold}.mono{font:14px monospace;fill:#4d6879}</style>']
    for i, name in enumerate(SIGNALS):
        y=90+40*i
        svg.append(f'<text class="head" x="20" y="{y+6}" style="fill:{COLORS[i]}">{"ABCDEF"[i]}</text>')
        svg.append(f'<text x="47" y="{y+6}">{name}</text>')
    for j, row in enumerate(cases[:3]):
        base = 178 + 259*j
        edge = row['cursor'] - row['start']
        assert edge == 360
        svg.append(f'<text x="{base+118}" y="28" class="head" text-anchor="middle">{TITLES[j]}</text>')
        svg.append(f'<text x="{base+118}" y="50" class="mono" text-anchor="middle">t = {row["cursor"]:,}</text>')
        svg.append(f'<rect x="{base}" y="63" width="236" height="253" fill="#fff" stroke="#d5e3e0"/>')
        svg.append(f'<rect x="{base+116}" y="64" width="4" height="251" fill="#e4c6a1"/>')
        for i, trace in enumerate(row['wave'].values()):
            origin = 90 + i*40
            def level(v):
                return origin + 10 - 20*v
            bit=trace[0]
            points=f'M{base} {level(bit)}'
            for tick in trace[1:]:
                bit=1-bit
                points+=f'H{base+236*tick/720:.2f}V{level(bit)}'
            path=f'{points}H{base+236}'
            svg.append(f'<path d="{path}" fill="none" stroke="{COLORS[i]}" stroke-width="2.2"/>')
            if edge in trace[1:]:
                svg.append(f'<circle cx="{base+118}" cy="{origin}" r="4" fill="{COLORS[i]}"/>')
            else:
                assert i=={1:1,2:0}[j]
                svg.append(f'<circle cx="{base+118}" cy="{level(trace[0])}" r="5" fill="white" stroke="{COLORS[i]}" stroke-width="2"/>')
        for px,label in [(4,'−4 µs'),(100,'0'),(188,'+4 µs')]:
            svg.append(f'<text x="{base+px if px!=100 else base+114}" y="343" class="mono">{escape(label)}</text>')
    svg.append('<text x="20" y="343" class="mono">90 MHz</text>')
    return '\n'.join(svg+['</svg>',''])


if __name__=='__main__':
    target=BASE/'docs/simultaneous.svg'
    target.write_text(render(json.loads(capture())))
