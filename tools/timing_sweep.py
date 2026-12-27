"""Compare two hypothetical WAIT → DRIVE schedules. No RTL or PDK required."""

from math import ceil


PHASES_PER_CLOCK = 1024
EXTERNAL_NS = 10 + 20  # Organizer pad + mux estimate, then a project setup/skew budget.


def reaction_cycles(edge, stride):
    """Return elapsed core clocks from an input change to registered drive.

    WAIT is already active. Two flops sample the level on every core clock.
    WAIT observes the old value of stage two. DRIVE takes the following slot.
    Slot zero suffices because the sweep covers the full two-clock period.
    """
    first = second = wait_done = False
    for tick in range(1, 9):
        if tick % stride == 0:
            if wait_done:
                return tick - edge
            wait_done = second
        first, second = tick > edge, first
    raise AssertionError("No response within the two-slot schedule")


def sweep(stride):
    # Midpoints avoid assigning a digital result to an edge exactly on a clock.
    for index in range(2 * PHASES_PER_CLOCK):
        edge = (index + 0.5) / PHASES_PER_CLOCK
        elapsed = reaction_cycles(edge, stride)
        first_wait_slot = stride * ceil((ceil(edge) + 2) / stride)
        assert elapsed == first_wait_slot + stride - edge
        yield elapsed


def main():
    print(f"External reserve {EXTERNAL_NS} ns. Equality counts as late.")
    print("design   core_MHz  SPI_MHz  late/phases")
    for design, stride in (("private", 1), ("slots", 2)):
        delays = list(sweep(stride))
        for core, spi in ((30, 1), (48, 4), (60, 4)):
            late = sum(d * 1000 / core + EXTERNAL_NS >= 500 / spi for d in delays)
            print(f"{design:8} {core:8} {spi:8}  {late}/{len(delays)}")


if __name__ == "__main__":
    main()
