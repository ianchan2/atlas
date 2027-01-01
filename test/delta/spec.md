# Delta strobe

A remote contact bank sends a snapshot. Report changed contacts only after a correctly timed strobe. This is a new digital exercise for Atlas 6AD8, not an external bus standard.

Use F alone, default pin map, page 0, at most 256 words, 60 MHz. Each request is one ordinary unpaused one-byte PUSH. The byte is an opaque station label, any value. Other lanes may be busy. No routes, listener, F service, extra host hints or restart between requests. The last accepted snapshot starts at zero after cold boot and persists across jobs regardless of station label.

Times are integer core ticks at the package. An interval [a,b) includes a and excludes b. Apply inputs before the rising edge. Check outputs after settlement on the same tick. UIO3 is always input only. UIO5 is an open-drain reply with ideal pull-up, one by release and zero by sinking. Both wires idle high. There is no external driver on UIO5.

* Let c be the tick when host CS rises to close the accepted PUSH. The peer starts by lowering UIO3 at t, 64 to 384 ticks after c inclusive. It raises UIO3 at r = t + w. The width w is an integer from 224 through 288. Only 256 qualifies.
* UIO3 stays high for 48 ticks starting at r. Then the peer sends an arbitrary snapshot byte MSB first, eight contiguous 24-tick cells starting at r + 48. It returns high at r + 240. Every request has this complete shape even if its width is wrong.
* On a qualifying strobe accept the snapshot. If it differs from the previous accepted snapshot, transmit exactly one reply starting at r + 320. Send one low start cell, the station label MSB first, then the eight-bit changed-contact mask MSB first (prior XOR new). All 17 cells are 16 ticks. Release from r + 592. No other drive is allowed. Repeated snapshots and mistimed strobes give no reply at all. A mistimed strobe must leave the stored snapshot unchanged.
* Finish normally by r + 700. The one fault-free host result must be the currently stored snapshot, including on silence. The host drains it before the next request. Consecutive c ticks are at least 1,536 ticks apart.

Out of scope are missing edges, other pulse widths, noisy data cells and analog margins. Only strobe width qualifies the frame. There is no data checksum.
