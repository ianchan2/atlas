// SPDX-License-Identifier: Apache-2.0
// RLE input on stdin, one binary (UO, OE, UIO) sample per clock on stdout.
#include "Vtt_um_ianchan2_proto.h"
#include <iostream>

int main() {
    Vtt_um_ianchan2_proto chip;
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int count, word;
    while (std::cin >> std::dec >> count >> std::hex >> word) {
        if(count<=0 || count>1000000 || word<0 || word>0x7ffff) return 2;
        while(count--) {
            chip.clk=0;
            chip.ena=(word>>17)&1;
            chip.rst_n=(word>>16)&1;
            chip.ui_in=(word>>8)&255;
            chip.uio_in=(word&255)&(~chip.uio_oe|chip.uio_out);
            chip.eval();
            const char done=chip.finished;
            chip.clk=1;
            chip.eval();
            if(chip.uio_oe & ~word & 255) return 3;
            std::cout.put(static_cast<char>(chip.uo_out));
            std::cout.put(static_cast<char>(chip.uio_oe));
            std::cout.put(static_cast<char>(chip.uio_out));
            std::cout.put(done);
        }
    }
    chip.final();
    return (std::cin.eof() && std::cout.good())?0:4;
}
