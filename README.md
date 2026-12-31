# 6AD7 R4 · Add a spare image and per-lane state

Use 512 words per lane as active and backup halves. Replace one image while peers run, retain eight private bytes and permit rollback. Initial timing control.

## Recovered checkpoint

This commit restores the archived design sources. The commit time records recovery. Its parent represents the design used for comparison. The RTL matches the original checksums. The supporting tests and tools, where present, are selected examples. For a self-contained verification entry point use the [current guide](https://github.com/ianchan2/jane-street-asic/blob/main/README.md).

Use `shasum -a 256 -c SHA256SUMS` to check this snapshot.
