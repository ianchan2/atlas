# SPDX-License-Identifier: Apache-2.0
"""Independent controls for an unlinked B replacement, 2026-12-31.

Replace exactly once in a disposable copy, identically in both instances.
Mutant and original must share assumptions and assertions. Witnesses below
are proposed triggers, not results. Check which property actually fails.
"""

MUTANTS = {
    # No accepted live transfer can start, even for a writable target.
    "ignore_marker": ("src/link.v", "wire marker = ", "wire marker = 1'b0 && "),
    # Clean successful B install. B still flips, but so do C's image and
    # (if not already set) backup. Compare next state without assuming it.
    "install_spill": (
        "src/link.v",
        "wire [5:0] update_mask = 6'b1 << target;",
        "wire [5:0] update_mask = 6'b11 << target;",
    ),
    # Legal management rollback, data B1 with B paused, drained, backed up.
    # Dropping the low address bit changes A's image instead of B's.
    "rollback_alias": (
        "src/link.v",
        "wire [5:0] old_mask = 6'b1 << data[2:0];",
        "wire [5:0] old_mask = 6'b1 << data[2:1];",
    ),
    # Alias A/B only on live access. First B LOAD word's final rise writes
    # A's alternate half too, even if a subsequent close refuses the update.
    # Observe A's actual memory enables and qualified address.
    "sram_alias": (
        "src/project.v",
        "wire addressed = (!live || updating) && addr[10:8] == BANK_ID;",
        "wire addressed = (!live || updating) && addr[10:9] == BANK_ID[2:1] && (updating || addr[8] == BANK_ID[0]);",
    ),
    # Overbroad release on update. A driving zero is enough. Compare UIO0
    # for default map, UIO4 for the swapped map. No data need change.
    "oe_release": (
        "src/project.v",
        "assign uio_oe = park ? 8'b0 : map_pads(lane_oe, pinmap);",
        "assign uio_oe = park || updating ? 8'b0 : map_pads(lane_oe, pinmap);",
    ),
    # Global ACK inhibit delays even a ready, unpaused unrelated queue.
    # Arrange a neighbor launchable with no local inhibit at B commit.
    # Check actual start, or queue consumption and engine busy next tick.
    "global_inhibit": (
        "src/project.v",
        "wire inhibit = xfer_q[i] || run_q[i] || queue_step || (stop_q[i] && active_source);",
        "wire inhibit = commit || xfer_q[i] || run_q[i] || queue_step || (stop_q[i] && active_source);",
    ),
}
