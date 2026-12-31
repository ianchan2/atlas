# 6E64 · Restore 64 words per lane with synchronous SRAM

Fetch row zero at launch, resolve the next address on issue and hold the memory output across stalls. The six banks now hold 384 words.

## Recovered checkpoint

This commit restores the archived design sources. The commit time records recovery. Its parent represents the design used for comparison. The RTL matches the original checksums. The supporting tests and tools, where present, are selected examples. For a self-contained verification entry point use the [current guide](https://github.com/ianchan2/jane-street-asic/blob/main/README.md).

Use `shasum -a 256 -c SHA256SUMS` to check this snapshot.
