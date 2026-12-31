# Optical controls

[The nine programs](optical7.py) exercise a choice made **after launch**. Each pair of trials queues the same two function bytes on lane A. At tick 4, A samples the synchronized UI3 input. Low selects the first byte and high selects the second. Both paths reach the first mark at tick 17 and return the selector followed by the chosen byte. Changing UI3 again leaves the choice intact.

The ideal clock is 1 MHz. One sample represents 1 µs. UO1 is low for a mark and high for a space or idle. The loopback connects UO1 to UI5. Lane B starts with a zero placeholder, waits for the first low and returns the chosen function as a right-justified byte. The separate Python decoder reads only the capture and checks exact span lengths, fixed fields and trailing idle. This is a digital envelope exercise. It excludes carrier generation, optical hardware, tolerance measurements and held-key behavior.

## Timing and scope

Each link points to the applicable JP1 DecodeIR section. The [DecodeIR notation guide](https://hifi-remote.com/wiki/index.php/DecodeIR_%28Readme%29#Brief_and_incomplete_guide_to_reading_IRP) specifies LSB-first order when no order is given. An extent includes trailing idle and is measured from the first mark. The addresses and functions below are example values. They imply no mapping to appliance buttons.

| Profile | Timing and fields exercised | Boundary of the check |
|---|---|---|
| [CanalSat](https://hifi-remote.com/wiki/index.php/DecodeIR#CanalSat) | 250 µs half-cells, MSB first. The start bit, device 21, subdevice 25 and two zeros precede seven function bits. | Initial T=0 only. The 89 ms gap and T=1 repeats are outside the capture. |
| [Blaupunkt](https://hifi-remote.com/wiki/index.php/DecodeIR#Blaupunkt) | 528 µs half-cells. Each word starts with a 528 µs mark and a 2,640 µs space. Ten ones precede an extra 39 units of space. The second word carries a one, seven function bits and device 2. | Function and device are LSB first. The 230-unit final gap is outside the capture. |
| [Elan](https://hifi-remote.com/wiki/index.php/DecodeIR#Elan) | 398 µs marks and one- or two-unit spaces, MSB first. Address 0x56 and its inverse precede a two-unit mark and two-unit space. The function and inverse end with a stop mark. | The decoder requires idle through 50 ms from the first mark. |
| [Barco](https://hifi-remote.com/wiki/index.php/DecodeIR#Barco) | Baseband 10 µs marks with 50 or 150 µs spaces. Device 13 precedes six function bits. A 250 µs space separates the two stop marks. | Stops at the second mark. The source's final `120m` item is omitted without assigning it a polarity. |
| [Proton](https://hifi-remote.com/wiki/index.php/DecodeIR#Proton) | An 8 ms mark and 4 ms space lead into address 0x39. A 500 µs mark and 4 ms space separate the function. Data spaces are 500 or 1,500 µs. | The decoder requires idle after the stop mark through 63 ms from the first mark. |
| [Viewstar](https://hifi-remote.com/wiki/index.php/DecodeIR#Viewstar) | Five 337 µs marks each precede eight units of space for zero or five for one. | Includes the stop mark and at least 5,729 µs of trailing space. |
| [Toshiba F12](https://hifi-remote.com/wiki/index.php/DecodeIR#F12) | Each 1,688 µs cell starts low for 422 or 1,266 µs. Device 5, H=0, A=1 and B=0 precede six function bits. Two equal 13-cell words have 14,348 µs of extra space between them. | Uses the Toshiba A=1 interpretation and requires exactly one function bit set. |
| [G.I.RG](https://hifi-remote.com/wiki/index.php/DecodeIR#G.I.RG) | A 5 ms mark and 3 ms space precede six function bits, subdevice 1 and address 0x24, MSB first. Each 1 ms data mark precedes 1 or 3 ms of space. | Ends at the stop mark and omits the 60 ms gap. |
| [Thomson](https://hifi-remote.com/wiki/index.php/DecodeIR#Thomson) | 500 µs marks with 2 or 4.5 ms spaces. Four low device bits encode 6, followed by T=1, a zero extra device bit and six function bits. | Uses the legacy field split. No Thomson7 reinterpretation, toggle sequencing or 80 ms extent. |

For Elan and Proton, HALT leaves the pin high. The capture checks the minimum idle time through the listed extent. A second launch at that boundary is outside the test.

## How lane B samples

For pulse-distance codes B skips the known fixed prefix and finds the rising edge at the end of each function mark. It samples after the shorter space plus half a mark, rounded down to a whole tick. A low sample means the next mark has begun. A high sample means a longer space. Waiting for low and then high finds the next mark end in either case. On Barco the sample falls five ticks into a short-path mark. Even the final 10 µs mark leaves ticks 8 and 9 for zero padding. Viewstar inverts its five gap decisions.

The biphase listeners sample the second half of each function cell. CanalSat starts at 8,375 µs and steps by 500 µs. Blaupunkt starts at 39,336 µs and steps by 1,056 µs, using the first device bit as a zero pad. F12 samples the first copy from 12,660 µs at 1,688 µs intervals. Two high samples in the gap become zero padding when B inverts the byte. These offsets are relative to the first observed mark. B extracts the function only. The pin decoder checks the fixed framing, complements and repeated word where applicable.
