# 6AD6 R3 · Preserve the second fault on a routed transfer

Correct a hidden double fault and guard linked rates. The routed 90 MHz result required further physical work. A later firmware fix uses C5FF for unconditional rejection.

## Recovered checkpoint

This commit restores the archived design sources. The commit time records recovery. Its parent represents the design used for comparison. The RTL matches the original checksums. The supporting tests and tools, where present, are selected examples. For a self-contained verification entry point use the [current guide](https://github.com/ianchan2/jane-street-asic/blob/main/README.md).

Use `shasum -a 256 -c SHA256SUMS` to check this snapshot.
