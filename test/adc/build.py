"""Build the optional AD7124 pipe client from a local, flat no-OS snapshot."""

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile


REVISION = "88588ae60c0235321549ff9a18dafcd03e6ba6bb"
VENDOR = {
    "ad7124.c": "b52737bfa57c2f45be60cea50500c8290d52edba7ea957a0ae83cb999a192381",
    "ad7124.h": "cb7a8cb5e9731b072543f3cdae47103938a1647fd272468f74bce18290472a52",
    "no_os_alloc.h": "907b412066a35239516cec1e6d856ed077120fa824f29c31b92b057680dba7a5",
    "no_os_delay.h": "833e43163d7c6c52c8fb8014203e142dbc28c22ef4124d508585d7325ebeeb3c",
    "no_os_error.h": "c06996158a7cbf19a6ff1018614c0d8e54939bf9c895d547ec1a1f51cb4d6174",
    "no_os_spi.h": "9381cdadf25dd16a77b90cf594aff8231970d719324cc93283285350dc538db8",
    "no_os_util.h": "92b67373acfe255bb01b6539b698f29518cf92e1feea2d1b80a70176dd61d2c0",
}
CLIENT = "feb0bda41513b745a4c7db5d473601760584f724ca2ebe4241f8708b4cdf74ad"


def checked_bytes(path, digest):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected a regular file: {path}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch: {path}")
    return data


def build(vendor: Path, folder: Path) -> Path:
    """Require a dedicated vendor directory and an existing empty output directory."""
    if vendor.is_symlink() or not vendor.is_dir():
        raise ValueError("vendor must be a directory, not a symlink")
    changed = {path.name for path in vendor.iterdir()} ^ set(VENDOR)
    if changed:
        raise ValueError(f"unexpected or missing no-OS inputs: {sorted(changed)}")
    if folder.is_symlink() or not folder.is_dir() or any(folder.iterdir()):
        raise ValueError("output must be an empty directory, not a symlink")

    sources = {name: checked_bytes(vendor / name, sha) for name, sha in VENDOR.items()}
    sources["client.c"] = checked_bytes(Path(__file__).with_name("client.c"), CLIENT)

    # Compile only the bytes just checked. Discard unrelated no-OS entry points
    # and their platform dependencies, leaving the SPI callback as the only shim.
    exe = folder.resolve() / "ad7124-client"
    strip = "-Wl,-dead_strip" if sys.platform == "darwin" else "-Wl,--gc-sections"
    with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
        for name, data in sources.items():
            (Path(tmp) / name).write_bytes(data)
        subprocess.run(
            ["cc", "-std=gnu11", "-O2", "-ffunction-sections", "-fdata-sections",
             strip, "client.c", "ad7124.c", "-o", str(exe)],
            cwd=tmp, env={"PATH": os.defpath, "TMPDIR": tmp}, check=True,
        )
    return exe


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vendor", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(build(args.vendor, args.folder))
