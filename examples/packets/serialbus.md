# Eight wired exchanges on one serial carrier

These programs exercise eight packet or instrument command formats over the same 8N1 carrier. All use the existing digital instruction set. A reads an asynchronous scripted peer on UI3, responds on UO1 and returns received fields to the host. The bench connects UO1 to UI5 so an independently programmed B captures traffic. A separate Python decoder reads only the output samples and checks the complete message. The first six cases change both OUT and the host readback when only peer stimulus changes.

| Manual and exercised subset | Trial evidence | A / B words |
|---|---|---:|
| [iRobot Create 2 OI](https://efcms.engr.utk.edu/ef230-2023-08/projects/roomba-s/create_2_Open_Interface_Spec.pdf), Input Commands and packets 21–26 | In a passive session A sends Sensors 21. State 0 selects charge and capacity. State 2 selects voltage and current. After a 16 ms dwell A sends Query List, then receives both big-endian words. B records all six request bytes. | 66 / 31 |
| [PTZOptics VISCA Inquiry Commands](https://amber.co.nz/Documents/CAM-200-PTZ_ViscaAPI_210907.pdf), zoom and focus position | An addressed inquiry selects position 130F or 6B24 hex from a single snapshot. B obtains the complete seven-byte reply. | 120 / 29 |
| [Mettler Toledo MT-SICS](https://www.mt.com/dam/product_organizations/industry/apw/generic/11781363_La_MAN_RM_MTSICS-APW_en.pdf), §2.1.2.1, COM, S and SI | Stable and immediate reads return 14.360 g stable or 14.362 g dynamic. B captures status, six visible weight characters and final LF. | 165 / 41 |
| [Advantech ADAM-4000](https://advdownload.advantech.com/productfile/Downloadfile3/1-2AZ5E3C/ADAM-4000_Series_User_manual_Ed.8_FINAL.pdf), §5.1.6 | At address 12h, channel 0 reads +1.2467 and channel 7 reads −2.8210. B obtains the signed readings and CR. Engineering units, optional checksum disabled. | 144 / 32 |
| [Epson ESC/VP21](https://download.epson.eu/pub/download/3211/epson321113eu.pdf), §2.2 and command tables | Power and input queries select different-length replies. B selects the length from the first byte and recovers the two digits, CR and ready colon. | 156 / 38 |
| [Stanford Research SIM922](https://www.thinksrs.com/downloads/pdfs/manuals/SIM922m.pdf), status commands and TERM | Two IEEE 488.2 serial queries return event-enable mask 16 or service-request-enable mask 32. B captures both digits and CRLF. | 124 / 23 |
| [SICK LMS1xx](https://cdn.sick.com/media/docs/1/31/331/operating_instructions_lms1xx_2d_lidar_sensor_en_im0031331.pdf#page=153), tables 239–242 | The full 26-byte CoLa-B device-state request triggers a 28-byte ready or standby reply. A computes the variable XOR from a fixed prefix seed. B checks the prefix and returns state, check byte and XOR residue. | 222 / 159 |
| [Winsen MH-Z19B](https://www.winsen-sensor.com/d/files/infrared-gas-sensor/ndir-co2-sensor/mh-z19b-co2-manual%28ver1_6%29.pdf#page=7), 86h | The nine-byte request selects CO₂ readout. A computes the negative sum for 500, 1,234 and 2,047 ppm. B returns bytes 1–8, including the checksum. | 153 / 32 |

The peer rounds each edge to its nearest model tick. Transmit cells use 104 clocks at 1 MHz for 9,600 baud, 52 at 1 MHz for 19,200 on OI and 52 at 3 MHz for 57,600 on CoLa-B. Actual transmit rates exceed nominal by 0.1603%. Receivers re-lock per byte. Payloads are synthetic and constrained to the illustrated formats. Mismatched requests are suppressed by the fixture, including the second OI request on an unsupported charging state. There is no general command parser, analog transceiver, hardware flow-control timing, physical sensor or device compliance test.

## Reproduce the model and build

Run from the repository root. The vector build uses a temporary directory that is removed on exit.

```sh
python3 -B breadth/firmware.py examples/packets/serialbus.py
python3 -B - <<'PY'
import hashlib, pathlib, sys, tempfile
sys.path.insert(0, 'breadth')
import wires
with tempfile.TemporaryDirectory() as temp:
    dst = pathlib.Path(temp)/'vectors'
    wires.main(dst, 'build', ['examples/packets/serialbus.py'])
    assert hashlib.sha256((dst/'stim.txt').read_bytes()).hexdigest() == \
        '0f967eb030e1eb2adda4afe8c349c2b7aa0b3cd03933b31fa6d0cfe53077b1e3'
PY
```

All 18 trials passed the model. The build checked B at three offsets and produced eight images for 1,963,543 clocks including loading and host traffic. RTL, gate simulation and physical tests are outside this result.

## Negative checks

The following model replay flips a stop sample in every output, removes each peer, flips a full data bit once in each relevant input character and corrupts whole checksum cells without damaging framing. OI alters just the charging-state byte, which must prevent the follow-up while preserving the initial request. The remaining packets must go silent when a request byte is altered.

```sh
python3 -B - <<'PY'
import sys
sys.path.insert(0, 'breadth')
import firmware as f
stops = missing = wrong = sums = 0
for c in f.programs(['examples/packets/serialbus.py']):
    mem = f.image({'A': c})[1]
    oi = c['name'].startswith('Create')
    width = 52 if oi or c['clock'] == 3 else 104
    for t in c['trials']:
        out = f.predict(c, t, mem)[0]
        assert 9*width <= t['damage'][1] - out.find(0) < 10*width
        assert f.inspect(c, t, (out, None, None)) == 'rejected'
        stops += 1
        try:
            f.predict(c, dict(t, input=[]), mem)
        except ValueError as exc:
            assert str(exc) == 'poll timeout'
            missing += 1
        start = t['input'][0][0]
        count = 1 if oi else 1 + (t['input'][-1][0]-start)//(10*width)
        for j in range(count):
            signal = f.drive(t)
            lo, hi = [start + round((10*j+i)*width*625/624) for i in (1, 2)]
            for k in range(lo, hi):
                signal[k] ^= 1
            edits = [(k,v) for k,v in enumerate(signal) if k and v != signal[k-1]]
            rx = bytes([t['rx'][0]^1])+bytes(4) if oi else bytes(len(t['tx']))
            bad = f.predict(c, dict(t, input=edits, rx=rx), mem)[0]
            if oi:
                assert bad[:1100] == out[:1100] and all(bad[1100:])
            else:
                assert all(bad)
            wrong += 1
        if c['name'].startswith(('CoLa', 'MH-Z19B')):
            cursor = 0
            for _ in t['expected']:
                last = out.find(0, cursor)
                cursor = last + 10*width
            bad = bytearray(out)
            for k in range(last+width, last+2*width):
                bad[k] ^= 1
            try:
                c['decode'](bytes(bad), None, None)
            except ValueError as exc:
                assert 'response grammar' in str(exc)
                sums += 1
assert (stops, missing, wrong, sums) == (18, 18, 134, 5)
print(stops, missing, wrong, sums)
PY
```
