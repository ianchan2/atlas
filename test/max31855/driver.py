# SPDX-License-Identifier: Apache-2.0
"""Optional check with the unmodified Adafruit parser and an in-memory SPI adapter."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
DIGESTS = {
    'Adafruit_MAX31855.cpp': '702114968d18fe489aa797a711b467971358414b8cf1db9fa4384762208d846a',
    'Adafruit_MAX31855.h': '8c1ba4cf4f1078a1426f42e01ca3dcf14713254844333260436917dc76b1eaba',
}
SPI = """
#include <cstdint>
#include <cstring>
#include <cmath>
#include <cassert>
class SPIClass {};
extern SPIClass SPI;
constexpr int SPI_BITORDER_MSBFIRST = 1, SPI_MODE0 = 0;
extern unsigned char packet[4];
struct Adafruit_SPIDevice {
    template<class... T> explicit Adafruit_SPIDevice(T...) {}
    bool begin() { return true; }
    void read(uint8_t *data, size_t length) {
        assert(length == 4);
        std::memcpy(data, packet, length);
    }
};
"""
HARNESS = """
#include "Adafruit_MAX31855.h"
#include <iostream>
SPIClass SPI;
unsigned char packet[4];
int main() {
    Adafruit_MAX31855 device(0);
    uint32_t word;
    while (std::cin >> std::hex >> word) {
        for (int i = 0; i < 4; ++i) packet[i] = word >> (24 - 8*i);
        double value = device.readCelsius();
        std::cout << int(device.readError()) << ' ' << int(device.readInternal()*16)
                  << ' ' << (std::isnan(value) ? 99999 : int(value*4)) << '\\n';
    }
}
"""


def signed(n, width):
    sign = 1 << (width-1)
    return (n ^ sign) - sign


def main(driver, returned):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for name, digest in DIGESTS.items():
            src = (driver/name).read_bytes()
            if hashlib.sha256(src).hexdigest() != digest:
                raise ValueError('unexpected driver source: '+name)
            (root/name).write_bytes(src)
        (root/'Arduino.h').write_text(SPI)
        (root/'Adafruit_SPIDevice.h').write_text('')
        (root/'compare.cpp').write_text(HARNESS)
        subprocess.run(['c++', '-std=c++11', '-DARDUINO=100', '-I.', 'compare.cpp',
                        'Adafruit_MAX31855.cpp', '-o', 'compare'], cwd=root, check=True)
        data = returned.read_text()
        result = subprocess.check_output(['./compare'], cwd=root, input=data, text=True)
    words = [int(v, 16) for v in (HERE/'words.txt').read_text().splitlines()]
    if [int(v, 16) for v in data.splitlines()] != words:
        raise ValueError('returned words differ from stimulus')
    expected = []
    different = 0
    for w in words:
        details = w & 7
        different += bool(details) != bool(w & 0x10000)
        expected.append((details, signed(w >> 4 & 4095, 12),
                         99999 if details else signed(w >> 18, 14)))
    if [tuple(map(int, s.split())) for s in result.splitlines()] != expected:
        raise ValueError('temperature or fault detail mismatch')
    print(f'{len(words)} driver decodes match, {different} D16/detail disagreements')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('usage: driver.py PATH_TO_DRIVER PATH_TO_RETURNED_TXT')
    main(Path(sys.argv[1]), Path(sys.argv[2]))
