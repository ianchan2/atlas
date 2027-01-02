# Optional AD7124 register client

This host program lets a test drive four register addresses through Analog
Devices' [no-OS driver at 88588ae60c0235321549ff9a18dafcd03e6ba6bb](https://github.com/analogdevicesinc/no-OS/tree/88588ae60c0235321549ff9a18dafcd03e6ba6bb/drivers/adc/ad7124).
It calls `ad7124_no_check_write_register` and `ad7124_no_check_read_register`
with `AD7124_USE_CRC`. The driver builds the command, appends write CRCs
and checks read CRCs. The adapter implements the platform SPI transfer
through standard input and output.

## Build from a local checkout

The seven upstream files carry the BSD-3-Clause identifier and Analog
Devices copyright notices. Keep them and the resulting executable outside
the project. The build uses the original bytes, including their notices.
It makes no network requests. Use standard Python 3 and a system C compiler.
The tested configuration uses Python 3.9 and Apple Clang on macOS.

From the directory containing `build.py`, set `NO_OS` to a checkout at the
revision above. These commands create a flat vendor directory and a separate
empty output directory.

```sh
scratch=$(mktemp -d)
mkdir "$scratch/vendor" "$scratch/bin"
cp "$NO_OS/drivers/adc/ad7124/ad7124.c" "$NO_OS/drivers/adc/ad7124/ad7124.h" "$scratch/vendor/"
for header in no_os_alloc.h no_os_delay.h no_os_error.h no_os_spi.h no_os_util.h
do
    cp "$NO_OS/include/$header" "$scratch/vendor/"
done
python3 -IB build.py "$scratch/vendor" "$scratch/bin"
```

Python callers can pass two `pathlib.Path` objects to `build(vendor, folder)`
and use the returned executable path. The builder checks the exact vendor
file set and SHA-256 hashes of the seven files and `client.c`. It compiles
only the checked bytes in a temporary directory. The linker discards unused
driver functions and their platform dependencies.

## Pipe protocol

Send one ASCII line per command, ending in LF. Use `W 09 80ab` for a write
or `R 09` for a read. Addresses `09` and `0a` take four data digits. Addresses
`29` and `2a` take six. Hex input accepts either case.

1. Read the flushed lower-case hex line containing every MOSI byte.
2. Send an equally long hex line containing every MISO byte, including the
   byte clocked during the command. The driver uses the transmitted command
   when checking the read CRC.
3. Read `OK` for a completed write, `OK` followed by a space and the full
   zero-padded value for a read, or `CRC` for a failed read checksum.
   The next command can follow immediately. Close input between commands
   to exit normally. Malformed input or a truncated exchange exits nonzero.

## Standalone check

The following fixed responses exercise a write, an incorrect read CRC,
a successful retry and a three-byte read in one process.

```sh
"$scratch/bin/ad7124-client" <<'END'
W 09 80ab
00000000
R 09
ff80ab53
R 09
ff80ab52
R 2a
00000001ce
END
```

Expected standard output

```text
0980abd4
OK
49000000
CRC
49000000
OK 80ab
6a00000000
OK 000001
```

A write succeeds when the transfer completes. Device acceptance needs
a separate readback. This standalone check establishes host-side framing
and checksum handling only. It does not run a simulator, initialize an ADC,
exercise conversion or timing behavior, or establish physical compatibility.
