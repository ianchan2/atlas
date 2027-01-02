# Two receivers and an outside set of recordings

The [sigrok dumps](https://github.com/sigrokproject/sigrok-dumps/tree/0ad13477abc959d37fc9a5acbd23901c371c9c76) include a caliper set to −123.45 mm. A short recording begins partway through a report. Can a 24-edge sample recover the sign as well as the digits?

The [extractor](extract.py) selects the first complete group of 24 rising edges, separated from other groups by more than 10 ms. On A, the [program](readers.asm) captures one bit on each clock rise. Host software reverses the packing order and applies the sign and units. On B a second program takes one humidity sensor bit 45 clocks into each high pulse. The host checks the sum of the first four bytes against the fifth.

## Count the missing cases

| Source | Files | Excerpts played | Independent decoder results | Matches |
|---|---:|---:|---:|---:|
| Caliper | 14 | 14 | 14 | 14 |
| AM230x and related sensors | 30 | 27 | 26 | 26 |

The [saved excerpts](windows.json) include each input file's hash, the original sample rate and starting position for extracted segments, and the run lengths. Every .sr file in both directories is accounted for. The 100, 200 and 300 microsecond low-request tests had no qualifying sensor window. The 500 microsecond case had a 511 µs initial low, shorter than the external decoder's 750 µs minimum. The five decoded bytes pass the checksum but have no complete external match. Each of the 41 extracted results is challenged by changing a bit.

Atlas receives the caliper window and the sensor reply, including only the last 60 µs of the low request. Host preprocessing identifies the windows and rounds edge locations to the nearest microsecond. The first 14 pairs run concurrently on one 1 MHz chip clock. The [checker](case.py) compares the actual serial queue responses and checks that no protocol outputs drive during reception. The digital models agreed for 402,440 clocks. This tests captured traffic with no physical connection or electrical noise model.

## Reproduce

Use Python 3.10 or later in the project root. [IHP simulator setup](../../examples/extensions/README.md#fresh-simulations)

```sh
python3 -IB test/recordings/case.py
python3 -IB test/recordings/case.py --kit "$KIT" --out "$(mktemp -d)/recordings"
```

To check provenance, point DUMPS at the pinned collection linked above. Set PD to a directory containing reviewed copies of the [AM230x decoder](https://github.com/sigrokproject/libsigrokdecode/blob/71f451443029322d57376214c330b518efd84f88/decoders/am230x/pd.py) named am230x.py and [caliper decoder](https://github.com/sigrokproject/libsigrokdecode/blob/71f451443029322d57376214c330b518efd84f88/decoders/caliper/pd.py) named caliper.py. The optional [adapter](oracle.py) checks their digests before executing the original Python code locally. It supplies edge callbacks, metadata, bit packing and annotation collection. It runs the isolated windows with the original sampling frequency. The native sigrok application is not required. The external decoder programs are not distributed here.

```sh
python3 -IB test/recordings/extract.py "$DUMPS" | cmp - test/recordings/windows.json
python3 -IB test/recordings/oracle.py "$PD" | cmp - test/recordings/sigrok.json
```

The instrument excerpts come from the public-domain [sigrok-dumps collection](https://github.com/sigrokproject/sigrok-dumps/blob/0ad13477abc959d37fc9a5acbd23901c371c9c76/README). See the [decoder outputs](sigrok.json) for the individual results.
