"""Reproduce the frozen tool inputs from the attributed distribution."""
from hashlib import sha256

# Both the complete source and the CAD payload are covered by SHA256SUMS
# and lock.json respectively. Require the exact attribution text as well.
PREFIX = {
    'librelane_plugin_sram_pdn.py': b"# Modified by Atlas contributors (2026) from Tiny Tapeout's SRAM example.\n# Recheck both supply rails after extension and retain readings. See NOTICE.\n",
    'odb_stripes.py': b"# Modified by Atlas contributors (2026) from Tiny Tapeout's SRAM example.\n# Check seven placements and split 27 VPWR stripes into 90 segments. See NOTICE.\n",
}


def payload(root, name, digest):
    if name.startswith('/') or '..' in name.split('/'):
        raise ValueError(name)
    source = root/name
    if source.resolve() != root.resolve()/name:
        raise ValueError(name)
    content = source.read_bytes()
    prefix = PREFIX.get(name, b'')
    data = content[len(prefix):]
    if not content.startswith(prefix) or sha256(data).hexdigest() != digest:
        raise ValueError(f'Changed packet file {name}')
    return data
