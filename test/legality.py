# SPDX-License-Identifier: Apache-2.0
"""One bit per 16-bit encoding, without program or lane restrictions."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.isa import decode


def legal(word):
    try:
        decode(word)
    except ValueError:
        return "0"
    return "1"


if __name__ == "__main__":
    Path("build/legality.mem").write_text("".join(legal(i) + "\n" for i in range(65536)))
