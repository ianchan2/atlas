"""Pin-level oracle for the combinational Tiny Tapeout bring-up revision."""


def baseline(ui_in, uio_in):
    """Return (dedicated data, bidirectional data, bidirectional enables)."""
    return (ui_in + uio_in) % 256, 0, 0
