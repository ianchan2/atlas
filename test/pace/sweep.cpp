// SPDX-License-Identifier: Apache-2.0
// Full two-state wrapper, driven only through package pins.
#include "Vtt_um_ianchan2_proto.h"
#include <array>
#include <fstream>
#include <iostream>
#include <stdexcept>
using std::array;
static Vtt_um_ianchan2_proto chip;
static unsigned long long tick;
static void require(bool ok, const char* what) {
    if (!ok) throw std::runtime_error(std::string(what)+" at "+std::to_string(tick));
}

static unsigned step(int ui=252, int bus=255, unsigned want=0xf20000, bool live=true) {
    chip.clk=0;
    chip.ui_in=ui;
    chip.ena=chip.rst_n=live;
    chip.uio_in=bus & (~chip.uio_oe | chip.uio_out);
    chip.eval();
    chip.clk=1;
    chip.eval();
    ++tick;
    unsigned pins=(chip.uo_out<<16)|(chip.uio_oe<<8)|chip.uio_out;
    require((pins & 0xfeffff)==want,"unexpected pin");
    return chip.uo_out&1;
}


static unsigned shift(int v) {
    // Bit response is sampled on the first clock of the NEXT cell.
    return step(v);
}

static void transaction(int lane, bool pop, int byte=-1) {
    static unsigned phase=0;
    unsigned word=(lane<<15) | ((pop?1:2)<<13) | 1;
    word|=__builtin_parity(word)<<9;
    unsigned response=0;
    for(int j=0;j<6;++j) step(248);
    for(int j=17;j>=0;--j) {
        int v=248+2*((word>>j)&1);
        unsigned prev=shift(v);
        if(j!=17) response=response*2+prev;
        step(v+1); step(v+1); step(v);
    }
    response=response*2+step(248);
    for(int j=1;j<4;++j) step(248);
    for(int j=0;j<14;++j) {
        auto ack=step();
        if(j==3) require(ack,"no command ACK");
    }
    require(!__builtin_parity(response) && (response>>15)==0,"parity or framing");
    require((response>>14)==phase,"wrong host phase");
    phase^=1;
    require((response&0x1fff)==(byte<0?0x800:0xc00+2*byte),"queue result");
}

static void boot(const char* file) {
    std::ifstream f(file);
    std::string bits;
    f>>bits;
    require(bits.size()==49264,"missing boot image");
    for(int j=0;j<12;++j) step(252,255,0xf20000,false);
    for(int j=0;j<16;++j) step();
    for(int j=0;j<6;++j) step(248);
    for(int j=0;j<49264;++j) {
        int v=248+2*(bits[j]=='1');
        auto prev=shift(v);
        if(j>24624 && j<=49248) require(prev==unsigned(bits[j-24625]=='1'),"echo");
        step(v+1); step(v+1); step(v);
    }
    for(int j=0;j<4;++j) step(248);
    for(int j=0;j<14;++j) {
        auto ack=step();
        if(j==3) require(ack,"no boot ACK");
    }
}

int main(int argc,char** argv) {
    try {
        require(argc==2,"give boot bits");
        boot(argv[1]);
        const int rx[]={3,5,7,6,1,3};
        const unsigned mask[]={0x20000,0x100000,0x400000,0x800000,0x200000,0x2000};
        unsigned jobs=0;
        for (int period=0;period<12;++period) for(int value=0;value<256;++value)
        for(int offset=-3;offset<=3;++offset) {
            array<unsigned,2900> drive,expect;
            drive.fill(0xfcff);
            expect.fill(0xf20000);
            int at=1450+((value+offset+3)%79);
            for(int i=0;i<6;++i) {
                transaction(i,false);
                int w=24+8*((period+i)%12), t=at-12*w;
                unsigned bit=1u<<(rx[i]+(i<4?8:0));
                auto low=[&](int a,int n) {for(int j=a;j<a+n;++j) drive.at(j)&=~bit;};
                low(t,w+offset);
                int data=value^(i*41);
                int reply=data^(53+29*i);
                auto answer=[&](int a){for(int j=a;j<a+w;++j) expect.at(j)^=mask[i];};
                answer(at);
                for(int k=0;k<8;++k) {
                    int b=i%2?k:7-k;
                    if(!(data&(1<<b))) low(t+(2+k)*w,w);
                    if(!(reply&(1<<(7-b)))) answer(at+(k+1)*w);
                }
                ++jobs;
            }
            for(int t=0;t<2900;++t) step(drive[t]>>8,drive[t]&255,expect[t]);
            for(int i=0;i<6;++i) transaction(i,true,value^(i*41));
            for(int i=0;i<6;++i) transaction(i,true);
        }
        chip.final();
        std::cout<<jobs<<" replies, "<<tick<<" wrapper clocks\n";
    } catch(const std::exception &e) {
        std::cerr<<e.what()<<"\n";
        return 1;
    }
}
