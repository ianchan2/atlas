# 6ED5 · Shorten the register and boot comparison paths

Simplify register decoding, hold local snapshots and defer the boot comparison by a clock. The later 85 MHz timing repair used six physical buffers and left this RTL unchanged.

## Recovered checkpoint

This commit restores the archived design sources. The commit time records recovery. Its parent represents the design used for comparison. The RTL matches the original checksums. The supporting tests and tools, where present, are selected examples. For a self-contained verification entry point use the [current guide](https://github.com/ianchan2/jane-street-asic/blob/main/README.md).

Use `shasum -a 256 -c SHA256SUMS` to check this snapshot.
