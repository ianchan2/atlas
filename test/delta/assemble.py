"""Round-trip F.asm with placeholder HALTs on the other lanes, in memory."""
from hashlib import sha256
from pathlib import Path
import atlas_asm

source = ''.join(f'.lane {i}\nHALT\n' for i in 'ABCDE') + Path('F.asm').read_text()
image, report = atlas_asm.compile_source(source)
listing = atlas_asm.disassemble(image)
assert atlas_asm.assemble(listing) == image
bank = report['banks']['F']
print('Header', report['header'], 'with placeholder HALTs')
print('F words', bank['used'], 'of 256')
print('F full 512-byte bank SHA256', sha256(image[-512:]).hexdigest())
print('Timing', bank['entries'])
print(listing[listing.index('.lane F'):], end='')
