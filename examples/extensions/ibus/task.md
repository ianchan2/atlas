# Blind task · FlySky iBus temperature sensor

Emulate one addressed telemetry sensor on Atlas 6AD8 at 60 MHz. Implement the sensor side of discovery, type identification and measurement on the same wire. Scope is the digital SENS link with an ideal pull-up, one sensor and one poll per job. Exclude radio, servo commands, daisy chaining, analog sensing and electrical conformance.

## Contract

Use one unchanged entry on A, pin map 0, queued count one. The external receiver sends on UIO0. Return data on UIO0 by pulling low or releasing only. Idle high. Do not drive during the request, on a rejected transaction, or after responding. Leave other A outputs idle. No reliance on seeing your own transmission. All other lanes belong to the tester. No host work between launch and completion.

A's only input byte is a sample s from 0 to 255. It carries no information about the poll. The simulated temperature is 11.2 + 0.1s °C. The sensor has address 1. Use a single program for any s and any of these requests.

* Every packet begins with its total length in bytes followed by the command byte. The high nibble is the operation, the low nibble the sensor address. End with a 16-bit check value equal to 65535 minus the sum of every preceding byte in this packet, low byte sent first.
* A request has length 4 and no data. The reply repeats the command byte and uses its own length and check value.
* Operation 8 discovers the sensor. Reply with no data.
* Operation 9 asks for type. Reply with data bytes 01 02 hex, meaning temperature and a two-byte measurement.
* Operation A hex asks for a sample. Reply with the unsigned 16-bit value 10 × (°C + 40), low byte first. Generate the reply including its check value on chip.
* On a valid addressed poll return the command byte as the job result with no fault. On bad length, wrong address, unsupported operation, wrong check byte, low stop bit or missing final byte, give no wire reply. Publish zero or report a polling timeout or level mismatch. A hardware watchdog, illegal operation or spurious success fails. The tester may clear a fault and rearm between jobs.

## Wire and timing

Non-inverted UART 115200 bit/s, one low start bit, eight data bits least significant first, one high stop bit. No interbyte gaps in either packet. On input, first start is 160–1200 ticks after launch. Each poll has a constant bit width within 1% of nominal. The tester rounds cumulative boundaries to nearest tick, ties up. If a stop bit is corrupted it is low for the whole bit. A truncated poll ends between bytes with the line idle.

Begin the response 5400–6600 ticks after the end of the last request stop cell. This 90–110 µs window is the exercise's turnaround budget. For a reply starting at tick T, transition edges must be within 80 ticks of T + n × 3125/6 for bit boundary n, with no extras. Decode all bits at their nominal centres. Hold the final stop through its centre and leave the wire released thereafter. Finish within 65,535 ticks from launch. Give your predictions for reply timing, result values, failure behavior and program footprint before wrapper runs.

The evaluator will replay identical input and image bytes alone and with another active lane. All A output data and enables, timestamps and results must match between runs. Passing requires every selected trial, including negative trials.

## Protocol references

The [IBusBM wire implementation](https://github.com/bmellink/IBusBM/blob/master/src/IBusBM.cpp#L181-L242) documents command handling, checksum, turnaround and byte order. Its [UART setup](https://github.com/bmellink/IBusBM/blob/master/src/IBusBM.cpp#L77-L86) sets the serial format. Betaflight 4.5.2 defines the [temperature ID](https://github.com/betaflight/betaflight/blob/4.5.2/src/main/telemetry/ibus_shared.h#L30-L36) and [temperature conversion](https://github.com/betaflight/betaflight/blob/4.5.2/src/main/telemetry/ibus_shared.c#L201-L210). These are interoperability references. The test limits and synthetic sensor range are local choices.
