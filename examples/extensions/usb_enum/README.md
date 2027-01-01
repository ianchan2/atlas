# From address zero to interrupt IN

Can endpoint 1 deliver a report if the device missed the host’s ACK for configuration status on endpoint 0?

Run from the project root with Python 3.10 or later.

```sh
python3 -IB examples/extensions/run.py usb_enum
```

Look for `reports 2a 35 2a 35` in each of the first two boots. The list counts acknowledged reports. Retries appear on the wire.

In the [pin viewer](../../../Atlas.html#signals), choose **USB IN · Already configured**. At tick 584,052 endpoint 1 starts sending DATA0 with byte `2A`. The host acknowledges it after the packet ends. Retrying the status transfer on endpoint 0 must leave endpoint 1 ready for DATA1.

Compare **Lost report ACK** at 629,332 with **Same report again** at 651,972. The OE5 waveform is identical. After one missing ACK and one damaged ACK, endpoint 1 still sends DATA1 with byte `35`. This time the host acknowledges it.

## What changes on the chip?

The host [derives two test addresses](case.py) from the SHA-256 digest of the [boot image](boot.asm). For each digest byte it pairs the low seven bits with their complement. It takes the first pair with an odd first address and two eligible addresses. The resulting pair is **73 and 54**. In these two boots the serial control bits match exactly. Only the USB receive inputs change. A third boot uses address 81 for a spacing test. The firmware is identical in all three boots.

| Lane | Words | Job |
|---|---:|---|
| A | 244 | Check request patterns including their check bits. Store the control stage, descriptor position and report toggle. |
| B | 255 | Check address, endpoint and CRC5. Decode SET_ADDRESS, check CRC16 and wait for a valid status ACK before switching addresses. |
| C | 95 | Time transmit enable and end the packet with two SE0 cells and one J. |
| D, F | 142, 161 | Send the selected line-coded packet including its PID, stuffing and CRC where applicable. Only one sinks D−. |

E is idle. The [fixture](pins.sv) duplicates D−/D+ on UI3/UI4 and UI5/UIO4. B grants a token from UO4 to UIO0. A shifts five command bits from UO1 to UI7, UI6 and UIO3. UO6 low enables an external driver, UIO7 low requests SE0 and UIO2 and UIO5 share a pulled-up D− line. During transmit the separate receiver sees J. These are ideal digital connections. The fixture supplies no device reply bits.

## How to break the exchange

Each 11,320-clock slot starts the same five jobs with zero input bytes. It then drains the results, attempts to clear faults and checks empty queues. The [peer](peer.py) schedules packets in advance. The observer decodes the actual input levels, predicts replies and advances state only on the appropriate handshake. It checks every output cell and idle gap. The [checker](case.py) also checks all three boots, state receipts, faults and which sink drove the shared wire.

- Read eight bytes at zero. Damage the address request, then lose and corrupt the status ACK. Address assignment waits for a good ACK. Neither an early poll at the new address nor a late setup at zero may get a reply.
- Supersede a configuration request with a new SETUP. Read the 18-byte device descriptor, nine-byte configuration header and 25-byte configuration. Lose a middle ACK on a different read in each boot. Test wrong OUT toggle, token CRC and premature status.
- Drop the ACK on the last header packet and send a valid OUT status immediately. A keeps that last packet replayable until DATA1 OUT confirms delivery. It does not parse the last data ACK. Even a redundant IN after that ACK could replay the last packet.
- Configuration takes effect before status. After the first report and a control status retry, change each address bit separately with valid CRC5. Require silence. Check delivered reports `2A 35 2A 35` and reject a swapped driver even when the wire looks correct.

The first version incorrectly kept endpoint 1 silent after a lost configuration status ACK. The [peer](peer.py) now rejects that silence. It also rejects losing the report toggle on the EP0 retry or failing to ACK the final OUT status.

## Timing and limits

Each of the first two boots exercises 51 transactions at 60 MHz, 40 clocks per bit (1.5 Mbit/s). The first response cell starts 160 clocks after SE0 returns to J. The peer probes early address readiness and compresses adjacent interrupt polls to 188.7 µs.

A separate six-transaction control allows 122,873 clocks (2.048 ms) after the address ACK. The host drops the configuration status ACK. Two endpoint 1 polls exactly 600,000 clocks (10 ms) apart deliver `2A` and `35`. Thirteen low-speed keep-alives sit on a 1 ms grid with lane jobs parked. This tests retention across gaps. It does not show autonomous keep-alive processing, USB attach, reset detection, electrical signaling or compliance.

This is a scheduled digital enumeration path. The receiver uses fixed-length line patterns. Its intended set is 1–122 excluding values congruent to 3 modulo 4 and the values 25 and 106, avoiding stuffing in supported incoming requests. The three addresses tested do not establish coverage of the whole set. Descriptors, lengths and report bytes are fixed. Other request orders, another SETUP while address assignment is pending and general endpoint behavior are outside the exercise.

For the complete first boot, [routed delays](../../../timed/README.md#usb-enumeration) show when the D− sink and transmit enable changed relative to one another.

For fresh RTL and gate simulations use the [kit instructions](../README.md#fresh-simulations) with `usb_enum`. Compare the [decision log](capture/decision.txt) and the separate [wire decoder](../usb_ep0/wire.py). The reference for packets, control transfers and descriptors is [USB 2.0](https://www.usb.org/document-library/usb-20-specification), §§5.7.4, 7.1.7.6, 8.5.3, 9.2.6 and 9.4.
