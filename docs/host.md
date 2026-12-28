# A626 resident host

Use [tools/host.py](../tools/host.py) after a [verified boot](programming.md#load-and-run). Run `python3 -B test/host_test.py` from the checkout. The codec uses standard Python and takes integer words. Your transport supplies 16 MSB-first strobes, the delayed reply, the separate receipt and evidence of session continuity.

## One request at a time

This offline example uses [link test vectors](../test/link_tb.sv). The caller would normally shift the returned command and pass actual samples to `receive`.

```python
from tools.host import Host

h = Host()                             # Fresh verified GO, phase 0
word = h.send(2, push=0x55, pop=True)
assert word == 0xb0ab
result = h.receive(0x0d54, None)       # Missing tail receipt
assert result.status == "unknown"

# Only if the same session and exclusive ordered transport are independently known.
probe = h.probe(same_session=True)
assert probe == 0x0201
result = h.receive(0x3d54, 1)
assert result.pushed and result.popped and result.reply.data == 0xaa
```

Lane numbers 0, 1 and 2 select A, B and C. A push of zero is a real byte. Omit `push` for a pop alone. All lanes share the phase and cache. Use one Host across them.

| Status | Queue decision |
|---|---|
| `accepted` | All requested operations were granted |
| `partial` | A combined request received just one grant. Check `pushed` and `popped` separately |
| `refused` | The acknowledged request received no grants. Phase still advanced |
| `unknown` | Grant fields and reply are None. The unresolved word stays in `h.pending`. Further mutations are blocked |
| `not_committed` | A trusted probe saw unchanged phase. Its cache is stale for this request and is discarded |

Only a granted pop consumes a result. Inspect `reply.fault` before treating `reply.data` as a received byte. A push receipt says nothing about peer acceptance or whether the job survived a later reset.

## Wire checks

At the nominal 60 MHz core and 6 Mbit/s link, select at tick 0. Raise STB at 5, 15, …, 155 and return it low five ticks after each rise. Deselect at 165. Sample DOUT one bit late at 15, 25, …, 165 and sample the receipt at 175. The [pin harness](../test/m2_pins.py) starts the next frame at 180.

| Signal | Bits from 15 to 0 |
|---|---|
| DIN | Lane 15–14, PUSH 13, POP 12, zero 11–10, parity 9, byte 8–1, final 1 |
| DOUT | Zero 15–14, phase 13, parity 12, ready 11, valid 10, fault 9, data 8–1, final 0 |

Both words use even parity. The link freezes status one core tick after synchronized rise 3. A probe has both operations clear and reports the last mutation's frozen status with **current** phase. Ordinary replies carry the phase before close. `command()` and `decode(word)` are stateless helpers. Only `Host.receive` checks receipt and phase together.

## Loss and retry limits

Pass `None` for missing samples. An absent or low receipt or malformed reply leaves the outcome unknown. Probe only with a single owner, uninterrupted session, exactly one unresolved mutation and an ordered link that cannot replay frames. A changed phase then identifies the cached decision. A contradictory ordinary phase locks the host.

If continuity is uncertain, call `h.lost_session()` before trusting a sample or sending anything else. This permanently locks that instance. Quiesce the peer and reconcile external effects before a fresh boot and new Host. The codec never retries automatically. One-bit phase cannot identify duplicates or a reboot. Parity misses some multiple-bit errors, including the command change from B0AB to B0AD that substitutes 56 for 55 hex.
