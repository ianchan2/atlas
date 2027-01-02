// SPDX-License-Identifier: Apache-2.0
// Two-state wrapper. Observe only package pins, including every clock of B.
#include "Vtt_um_ianchan2_proto.h"
#include <array>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

using Bytes = std::vector<unsigned>;
static Vtt_um_ianchan2_proto chip;
static unsigned tick, reads, events;
static void require(bool ok, const std::string& what) {
    if (!ok) throw std::runtime_error(what+" at tick "+std::to_string(tick));
}

// A low after idle starts a UART byte. Check the complete 24-clock cells,
// including start and stop, then resume watching for any extra transmission.
static Bytes received;
static unsigned age, byte_b;
static void observe(bool bit) {
    if (!age && bit) return;
    unsigned cell=age/24;
    if (cell==0) require(!bit, "B start");
    else if (cell==9) require(bit, "B stop");
    else if (!(age%24)) byte_b|=unsigned(bit)<<(cell-1);
    else require(bit==((byte_b>>(cell-1))&1), "B data timing");
    if (++age==240) {
        received.push_back(byte_b);
        ++events;
        byte_b=age=0;
    }
}

static unsigned step(unsigned ui=252, unsigned mosi=1, bool live=true) {
    chip.clk=0;
    chip.ena=chip.rst_n=live;
    chip.ui_in=ui;
    chip.uio_in=(254|mosi)&(~chip.uio_oe|chip.uio_out);
    chip.eval();
    chip.clk=1;
    chip.eval();
    ++tick;
    require(!(chip.uio_oe&1), "MOSI contention");
    observe(chip.uo_out&16);
    return chip.uo_out&1;
}

static void link_frame(const std::string& bits, bool boot) {
    require(bits.size()==(boot?49264:18), "host length");
    for (int i=0;i<6;++i) step(248);
    for (unsigned j=0;j<bits.size();++j) {
        unsigned v=248+2*(bits[j]=='1');
        auto echo=step(v);
        if (boot && j>=24625 && j<=49248)
            require(echo==unsigned(bits[j-24625]=='1'), "boot echo");
        step(v+1); step(v+1); step(v);
    }
    for (int i=0;i<4;++i) step(248);
    for (int i=0;i<14;++i) {
        auto ack=step();
        if (i==3) require(ack, boot?"boot ACK":"arm ACK");
    }
}

static void boot(const char* path) {
    std::ifstream in(path);
    std::string image,arm;
    in>>image>>arm;
    for (int i=0;i<12;++i) step(252,1,false);
    for (int i=0;i<16;++i) step();
    link_frame(image,true);
    link_frame(arm,false);
    for (int i=0;i<100;++i) step();
}

static unsigned crc(const Bytes& data) {
    unsigned r=0;
    for (auto b:data) {
        r^=b;
        for (int i=0;i<8;++i) r=((r<<1)^(r&128?7:0))&255;
    }
    return r;
}

static Bytes frame(unsigned cmd,unsigned value) {
    Bytes data={cmd,128};
    if (cmd&32) data.push_back(0);
    data.push_back(value);
    data.push_back(crc(data));
    return data;
}

// Mode 3. Delay counts wrapper edges with both SCK high and CS low
// following the final falling half cell. Zero raises SCK and CS together.
static Bytes spi(const Bytes& tx,unsigned count,unsigned delay=70) {
    Bytes rx(tx.size());
    for (int j=0;j<40;++j) step(244);
    unsigned bit=1;
    for (unsigned n=0;n<count;++n) {
        bit=(tx.at(n/8)>>(7-n%8))&1;
        for (int j=0;j<50;++j) step(228,bit);
        rx[n/8]=(rx[n/8]<<1)|((chip.uo_out>>1)&1);
        unsigned high=n+1==count?delay:50;
        for (unsigned j=0;j<high;++j) step(244,bit);
    }
    // Leave room for one complete 240-clock event before any readback.
    for (int j=0;j<320;++j) step(252,bit);
    return rx;
}

static constexpr unsigned addr[]={0x09,0x0a,0x29,0x2a};
static std::array<unsigned,4> saved;
static void readback(int only) {
    for (unsigned i=0;i<4;++i) {
        if (only>=0 && i!=unsigned(only)) continue;
        auto expected=frame(addr[i]|64,saved[i]);
        Bytes tx(expected.size());
        tx[0]=expected[0];
        auto rx=spi(tx,tx.size()*8);
        for (unsigned j=1;j<rx.size();++j)
            require(rx[j]==expected[j],"read address "+std::to_string(addr[i])+
                    " byte "+std::to_string(j)+" got "+std::to_string(rx[j])+
                    " expected "+std::to_string(expected[j]));
        ++reads;
        require(received.empty() && !age,"unexpected B event during read");
    }
}

static bool trial(unsigned slot,unsigned value,const Bytes& tx,
                  unsigned bits,unsigned delay,bool all=true) {
    require(saved[slot]!=value, "invisible edit");
    spi(tx,bits,delay);
    bool committed=!received.empty();
    require(!age && (!committed || received==Bytes{value}), "B event shape/count");
    received.clear();
    if (committed) saved[slot]=value;
    readback(all?-1:int(slot));
    return committed;
}

int main(int argc,char** argv) {
    try {
        require(argc==3,"give boot/arm bits and first or fixed");
        bool first=std::string(argv[2])=="first";
        require(first || std::string(argv[2])=="fixed","unknown image");
        std::cout<<argv[2]<<" image"<<std::endl;
        unsigned cutoff=first?11:54;
        boot(argv[1]);
        require(received.empty() && !age,"unexpected B event before writes");
        unsigned prefixes=0,flips=0,controls=0,pairs=0;
        auto good=[&](unsigned i,unsigned value){
            auto tx=frame(addr[i],value);
            require(trial(i,value,tx,tx.size()*8,70),"full write");
            ++controls;
        };
        for (unsigned i=0;i<4;++i) good(i,0x31+3*i);
        for (unsigned i=0;i<4;++i) {
            unsigned value=0xb6+i;
            auto tx=frame(addr[i],value);
            unsigned bits=tx.size()*8;
            for (unsigned n=0;n<bits;++n) {
                require(!trial(i,value,tx,n,70),"prefix accepted "+std::to_string(n));
                ++prefixes;
                auto changed=tx;
                changed[n/8]^=128>>(n%8);
                require(!trial(i,value,changed,bits,70),"flip accepted "+std::to_string(n));
                ++flips;
            }
            std::string pattern;
            for (unsigned delay=0;delay<=70;++delay) {
                unsigned candidate=saved[i]^255;
                bool pass=trial(i,candidate,frame(addr[i],candidate),bits,delay);
                require(pass==(delay>=cutoff), "write boundary");
                pattern+=pass?'1':'0';
            }
            std::cout<<"addr 0x"<<std::hex<<addr[i]<<std::dec
                     <<" committed at delays 0..70: "<<pattern<<std::endl;
            good(i,value);
            // Check both sides of the measured transition for every data
            // byte. The first write must leave the previous value intact.
            for (unsigned b=0;b<256;++b) {
                auto data=frame(addr[i],b);
                require(!trial(i,b,data,bits,cutoff-1,false),"committed early");
                require(trial(i,b,data,bits,cutoff,false),"committed late");
                ++pairs;
            }
        }
        // An address bit can shorten the frame. If the low byte of the
        // long write equals the shorter CRC, the prefix is a valid write
        // of zero. Only the first image accepts it with more clocks.
        for (unsigned i=0;i<2;++i) {
            unsigned low=frame(addr[i],0).back();
            auto changed=frame(addr[i+2],low);
            changed[0]^=32;
            bool alias=trial(i,0,changed,40,70);
            require(alias==first, "extra byte after short frame");
            std::cout<<"address flip 0x"<<std::hex<<addr[i+2]<<" -> 0x"<<addr[i]
                     <<", low 0x"<<low<<std::dec<<": short write "<<alias<<"\n";
        }
        chip.final();
        std::cout<<prefixes<<" rejected prefixes, "<<flips<<" rejected bit flips, "<<controls
                 <<" full controls, "<<pairs<<" adjacent pairs, "<<reads<<" readbacks, "<<events
                 <<" B bytes, "<<tick<<" wrapper clocks\n";
    } catch(const std::exception& e) {
        std::cerr<<e.what()<<"\n";
        return 1;
    }
}
