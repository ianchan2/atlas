# Did a rejected message change anything?

Lane A keeps a rolling receipt. Each new request advances it. If a reply is lost, a valid retry must return the same receipt. A damaged request must leave the receipt unchanged and the wire silent.

In [Interactive → Protocols](../../../Atlas.html#signals), compare the three **Ledger** captures. At tick **480,346**, A starts returning `DC 1A`. The requester discards the reply and retries at 33 clocks per bit instead of 31. At **485,026** A sends the same bytes. Flip one bit of the request CRC and A leaves its pin released at **489,598**. How can we tell whether it also kept the receipt?

From the project root, replay the saved trace with Python 3.10 or later.

```sh
python3 -IB examples/extensions/run.py ledger
```

Look for `ledger saved 1450500`. Rows `a`, `b` and `c` show the three requests above.

## What was blind

On 31 December 2026 an independent AI selector set this [custom digital task](SPEC.md) against commit `683c2b9a` and [sealed the inputs](task.sha256) at 21:43:25 UTC. The programmer saw [the ordered inputs](vectors.json) and [programmer kit](KIT.sha256) but no RTL, examples, checker or pin records. A separate AI session wrote the [wire observer](monitor.py) without seeing the answer. The [103-word program](A.asm) assembled on the first try after 41 seconds. The programmer froze it and [instruction predictions](predict.py) after 109 seconds, before simulation. These are local agent times excluding integration, peer design and review.

## What the pins establish

A handles 1–4 data bytes and CRC-8 on UI4 after a falling UI3 edge. It re-centers on each byte. In the 18 sealed attempts, six requests advance the receipt, four repeat it and eight get silence. Two replies are deliberately ignored. Every valid reply starts on UIO0 exactly 374 clocks after the first edge of the request checksum. [All replies and adjacent traffic](capture/decision.txt) were checked on the wrapper.

The same image boots three times. Run A alone, A with [B](B.asm) and [D](D.asm), then both neighbors without A requests. Each session has 82,944 clocks without a host transaction. A pulse on UI5 selects B’s serial byte on UIO4. A pulse on UI6 selects D’s low width on UIO2. All three drive low together for 487 clocks. The [checker](case.py) combines the isolated traces and matches all 23 nonserial output and enable bits on every concurrent clock.

## Two ways to get the right answer by accident

An early write on bad stop `k` could silently change `2F` to `BA`. Request `m` would still return `BA 2F` as a duplicate. Even a perfect match to the original answers would miss that fault.

A fourth cold boot adds [eight immediate probes and eight new inputs](probes.py) without changing the firmware. Retry the preceding valid message after each rejection. After `k` and `l`, the observed response is `2F CD`. The hypothetical early write would give `49 F8`. After corrupted payload `e` the equivalent pair is `DC 1A` versus `F4 C2`.

Run `python3 -IB examples/extensions/ledger/test_monitor.py` to inject wrong replies into the sampled trace with valid reply CRCs. The observer rejects the three early writes and the six lost writes below.

A missing first store could also escape. The identical retry would compute the right response again and restore the lost write. In a fifth cold session the requester changes the payload and CRC immediately after each of six new requests while keeping the sequence bit. For `a` followed directly by `d`, the correct replies are both `DC 1A`. Losing the first store would produce `DB 0F` on the second reply. Run `python3 -IB examples/extensions/ledger/probes.py examples/extensions/ledger/vectors.json` to see the six predictions.

## Fresh simulations

Set `KIT` and create a temporary directory as in the [simulation setup](../README.md#fresh-simulations). Run this command in the same shell.

```sh
python3 -IB examples/extensions/run.py ledger --model both --kit "$KIT" --out "$work/ledger"
```

The RTL and functional gate traces each cover 1,450,500 clocks, including all five boots. The 360 extra programmer predictions are software only.

This is a stop-and-wait exercise with a one-bit sequence and a seven-bit digest. Neither uniquely identifies an old request. The reply precedes the final store. Power loss or deselection can interrupt it and erase state. Missing bytes can time out. The model assumes ideal pull-ups, complete requests and digital 90 MHz sampling. Rate changes are between requests.
