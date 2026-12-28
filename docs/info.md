## How it works

Three independent engines each execute a 64-word program. Each word is 16 bits. Programs can use a private nine-bit delay changed by the host when the lane is idle with an empty transmit queue. A program can drive pins, wait, sample, shift, loop and branch. A serial link loads and verifies the three programs before enabling work. The host supplies one to eight bytes per job according to the loaded header. Each lane has separate eight-entry transmit and result queues. Successful HALT makes all results of one job visible together. A fault reports one error, releases bidirectional pins and stops that lane until reset.

## How to test

Run make check in the repository. The main example loads the A636 image, compares every returned program bit, sends GO and runs an eight-byte SPI exchange, a UART transmission and a single-byte I2C write concurrently. At the 60 MHz design target, setting ui[4] low selects 1 MHz SPI and high selects 500 kHz in this program. The assembler and host timing are described in the repository programming guide.

Hold rst_n low for several clocks with ena high, host CS_n high and STB low. During reset, uo reads 0x52 and the bidirectional outputs are disabled. After reset keep CS_n high for ten clocks before boot. Reselecting the design requires a complete reload.

## External hardware

Provide a digital clock and a host able to exchange synchronous bit streams. Connect peers to the pins assigned by the loaded programs. Use external pull-ups for open-drain signals including SCL and SDA. Confirm voltage compatibility, rise time and exclusive drive ownership before connecting devices. This revision has been exercised in digital simulation.
