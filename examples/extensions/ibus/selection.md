# Selection record

Atlas 6AD8 freeze supplied as commit 2e2ed01b07036b7ecd09a5cddeb319ee74e146c7 on 2026-12-31 at 07:45:15 UTC. The independent selector began reading at 07:46:11 UTC. This is a new post-freeze exercise. No earlier held-back exercise was consulted or selected.

I read the project GOAL and requirements and reviewed the frozen programmer guide, lane limits, ISA and catalogue. I chose FlySky iBus telemetry as the first candidate because a real receiver asks distinct questions of a sensor over one half-duplex wire. It requires decoding and returning checked data. The longest legal wire exchange takes about 52,084 ticks at nominal rate plus turnaround and launch offset, inside the 65,535 tick budget at 60 MHz. Other lanes remain available. No candidate implementation, dry run, simulation, solution or checker informed selection.

Case-insensitive ripgrep filename-only search at 07:46 UTC found no hits in prior work/asic-day or Jane Street outputs for FlySky, Fly-Sky, Fly Sky, IBusBM, isolated iBus, i-bus or i.bus, ibus_telemetry, iBusTelemetry, FS-iA6B, TGY-iA6, AFHDS 2A, FS-CTM01, FS-iA10, IBUS_COMMAND or IBUS_SENSOR. Included hidden and ignored files of types txt md py asm html rst c h v sv sh tcl js yml yaml json up to 2 MiB. Excluded .git and the active engineering tree. Also reviewed frozen catalogue names directly. This bounds the novelty check to recorded material.

Public sources in task.md checked after freeze. The selector authored all inputs, choosing adjacent samples across a reply checksum carry, extrema, repeated requests, two rate offsets, a different addressed poll with valid checksum, damaged check bytes, malformed framing, an unsupported operation, a bad size and truncation. No resampling or exclusions after viewing results. Supply only task.md and frozen programming documentation and software to the implementer. Keep inputs with the independent evaluator until predictions are recorded.

Sealed at 2026-12-31 07:47:44 UTC.
