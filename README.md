# FF04 · Move each loader read address next to its bank

Register four local six-bit rows to shorten the path from the serial loader. The six-lane local rows later reuse this approach.

## Recovered checkpoint

This commit restores the archived design sources. The commit time records recovery. Its parent represents the design used for comparison. The RTL matches the original checksums. The supporting tests and tools, where present, are selected examples. For a self-contained verification entry point use the [current guide](https://github.com/ianchan2/jane-street-asic/blob/main/README.md).

Use `shasum -a 256 -c SHA256SUMS` to check this snapshot.
