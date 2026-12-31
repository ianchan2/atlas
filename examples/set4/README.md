# Try a different acknowledgement

From the project root run these commands in Python 3.10 or later. The first regenerates the programs and plotted windows and checks the recorded pins. The second exports one program for inspection.

```sh
python3 -IB collection.py --set 4 verify
python3 -IB example.py 'Arm SWD AP write' --out /tmp/atlas-one
```

Open the catalogue in [Atlas.html](../../Atlas.html), go to Set 4 and choose **SWD**. Keep the four queued bytes fixed. Look at the target acknowledgement. A WAIT leads to a second request before any data. A FAULT ends the transfer. No target register is modeled.

## What runs on the chip?

- [Five computer links](peripheral.md) include senders that distinguish WAIT, bad CRC and negative acknowledgements.
- [Five field buses](fieldbus.md) exercise permission, retries and address selection over asynchronous serial links.
- [Five telemetry examples](radio.md) include a responder, a relay and complete format units.
- [Four wire formats](direct.md) include an on-chip decoder for balanced six-chip words and two local status selections.

The peer supplies scheduled digital levels. Some trials have a second program decoding an output on the same chip. Others have an independent software decoder only. All four groups share the [inventory](../../evidence/set4/counts.json). Its two input roles are counted independently. In particular, a scripted status bit is an input, even when no other party sends a request. A negative test of the software observer does not establish that firmware would reject the same corruption.

## Challenge the models

Run `python3 -IB test/set4/check.py` to try missing peers, damaged symbols and stale checks. This [test](../../test/set4/check.py) uses the instruction model. For example, replacing a valid NFCIP-1 slot limit with an invalid one and recomputing the CRC leaves the receiver residue good. The external decoder rejects the invalid field. The receiver checks less than the decoder.

## Rebuild the evidence

Use fresh output paths. Set `KIT` and the Icarus tools as in [verification](../../docs/verification.md). The first command needs no PDK. The second verifies the generated stimulus against the lock before simulation. The third checks both full traces against the archived records. For a lower memory limit use one job.

```sh
python3 -IB collection.py --set 4 build /tmp/atlas-input4
python3 -IB simulate.py set4 /tmp/atlas-run4 --kit "$KIT" --model both --jobs 4 --lock /tmp/atlas-input4/lock.json
python3 -IB collection.py --set 4 export /tmp/atlas-run4
```

Set 4 uses its own image and trial numbering. The original three groups retain their own archived captures. All rates here describe ideal digital simulation. See the [timing experiment](../../timed/README.md) for different workloads with routed propagation delays.
