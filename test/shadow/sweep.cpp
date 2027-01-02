// SPDX-License-Identifier: Apache-2.0
// Independent I2C controller and removable instrument. Only top-level pins.
#include "Vtt_um_ianchan2_proto.h"
#include <algorithm>
#include <array>
#include <bitset>
#include <fstream>
#include <iostream>
#include <numeric>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>

using std::array;
static Vtt_um_ianchan2_proto chip;
static unsigned tick, trial, address, cell;
static const char *operation;
static std::mt19937 rng(0x5ad0);
static int between(int a, int b) { return a + rng() % (b - a + 1); }

template<size_t N>
static void shuffle(array<int, N>& deck) {
    for (int i = N - 1; i > 0; --i) std::swap(deck[i], deck[between(0, i)]);
}

static void check(bool ok, const char *why) {
    if (!ok) throw std::runtime_error(why);
}

// Open drains. UIO3/5 and UIO7/6 see the same SCL/SDA pair respectively.
// Compare drive enables, not just the resolved bus. Two low drivers are a fault.
static bool scl = true, controller = true, instrument = true;
static bool released() { return !(chip.uio_oe & 0x20); }
static int step(int ui = 252, bool live = true, int release = 1) {
    chip.ui_in = ui;
    chip.ena = chip.rst_n = live;
    for (int edge = 0; edge < 2; ++edge) {
        bool sda = controller && instrument && released();
        chip.uio_in = 0x17 | (scl ? 0x88 : 0) | (sda ? 0x60 : 0);
        chip.clk = edge;
        chip.eval();
        check((chip.uo_out & 0xfe) == 0xf2 && chip.uio_out == 0 &&
              !(chip.uio_oe & ~0x20), "unexpected pin or active high drive");
        check((controller && instrument) || released(), "dual SDA drive");
        check(controller || instrument, "dual external drive");
        if (release >= 0) check(released() == bool(release), "wrong Atlas SDA drive");
    }
    ++tick;
    return chip.uo_out & 1;
}

static void idle(int n, int ui = 252) {
    for (int i = 0; i < n; ++i) step(ui);
}

static void boot(const array<std::string, 4>& wire) {
    operation = "boot";
    for (int i = 0; i < 12; ++i) step(252, false);
    idle(16);
    for (int j = 0; j < 4; ++j) {
        const auto& bits = wire[j];
        idle(6, 248);
        unsigned reply = 0;
        for (unsigned i = 0; i <= bits.size(); ++i) {
            int ui = 248 + 2 * (i < bits.size() && bits[i] == '1');
            int out = step(ui);  // response from previous cell
            if (!j && i > 24624 && i <= 49248)
                check(out == bits[i - 24625] - '0', "boot readback");
            if (j && i > 3) reply = 2 * reply + out;
            if (i < bits.size()) {
                step(ui + 1);
                step(ui + 1);
                step(ui);
            }
        }
        idle(3, 248);
        idle(3);
        check(step(), "missing host ACK");
        idle(10);
        if (j) check(!__builtin_parity(reply) && (reply >> 14) == unsigned(j == 2),
                     "command parity or phase");
    }
}

enum Source { Master, Sensor, Atlas };
static int low, high, setup;
static int min_setup = 600, max_delay = 0;

// Change external SDA only in SCL low. Atlas must stay passive unless
// replying. Allow one transition to the required state, then no glitches.
static void bit(Source source, bool value) {
    ++cell;
    scl = false;
    int delay = between(2, 24);
    bool want = source != Atlas || value;
    bool settled = released() == want;
    for (int i = 0; i < low; ++i) {
        if (i == delay) {
            controller = source != Master || value;
            instrument = source != Sensor || value;
        }
        step(252, true, settled || i >= low - setup ? int(want) : -1);
        if (!settled && released() == want) {
            settled = true;
            min_setup = std::min(min_setup, low - i - 1);
            max_delay = std::max(max_delay, i + 1);
        }
    }
    scl = true;
    for (int i = 0; i < high; ++i) {
        step(252, true, want);
        check((controller && instrument && released()) == value, "wrong SCL-high bit");
    }
}

static unsigned misses, teaches, hits;
static std::bitset<601> periods;
static void read_byte(int addr, Source target, int data, int period) {
    address = addr;
    cell = 0;
    operation = target == Master ? "absent" : target == Sensor ? "learn" : "replay";
    check(addr >= 8 && addr <= 119, "reserved address");
    bool standard = period == 600;
    low = standard ? between(282, 360) : between(90, period - 60);
    high = period - low;
    setup = standard ? 15 : 6;
    periods.set(period);

    // 300 idle clocks between STOP and START, one UI7 falling edge.
    int advance = between(80, 200);
    idle(300 - advance);
    idle(20, 124);
    idle(advance - 20);
    controller = false;
    idle(standard ? 240 : 60);
    for (int i = 6; i >= 0; --i) bit(Master, (addr >> i) & 1);
    bit(Master, true);
    if (target == Master) {
        bit(Master, true);  // address NACK, both devices absent
        ++misses;
    } else {
        bit(target, false);  // target owns address ACK and byte
        for (int i = 7; i >= 0; --i) bit(target, (data >> i) & 1);
        bit(Master, true);   // controller NACK
        if (target == Sensor) ++teaches;
        else ++hits;
    }
    bit(Master, false);      // STOP setup
    controller = true;
    idle(1);
}

static array<int, 8> rates() {
    array<int, 8> p = {150, 150, 150, between(151, 174), between(175, 200),
                       between(201, 230), between(231, 300), 600};
    shuffle(p);
    return p;
}

static void run(const array<std::string, 4>& wire) {
    // Each column is a separate permutation of all bytes. Rotate a deck
    // of legal addresses to get distinct keys in each table and full
    // marginal coverage in each slot. Reshuffle every 112 boots.
    array<array<int, 256>, 8> data;
    for (auto& column : data) {
        std::iota(column.begin(), column.end(), 0);
        shuffle(column);
    }
    array<int, 112> deck, offsets;
    std::iota(deck.begin(), deck.end(), 8);
    std::iota(offsets.begin(), offsets.end(), 0);
    array<std::bitset<256>, 8> seen_data;
    array<std::bitset<112>, 8> seen_addr;
    int previous = 0;
    for (trial = 0; trial < 256; ++trial) {
        boot(wire);
        if (trial) read_byte(previous, Master, 0, between(150, 210));
        if (trial % 112 == 0) {
            shuffle(deck);
            shuffle(offsets);
        }
        array<int, 9> keys;
        for (int i = 0; i < 9; ++i) keys[i] = deck[(trial + offsets[i]) % 112];
        auto teach_rate = rates();
        auto replay_rate = rates();
        for (int i = 0; i < 8; ++i) {
            read_byte(keys[i], Master, 0, between(150, 200));
            read_byte(keys[i], Sensor, data[i][trial], teach_rate[i]);
        }
        int ninth = keys[8];
        int extra = between(0, 255);
        read_byte(ninth, Sensor, extra, between(150, 300));
        read_byte(ninth, Master, 0, between(150, 300));
        array<int, 8> order = {0, 1, 2, 3, 4, 5, 6, 7};
        shuffle(order);
        for (int i : order) {
            read_byte(keys[i], Atlas, data[i][trial], replay_rate[i]);
            seen_data[i].set(data[i][trial]);
            seen_addr[i].set(keys[i] - 8);
        }
        previous = keys[order.back()];
    }
    idle(300);
    for (int i = 0; i < 8; ++i)
        check(seen_data[i].all() && seen_addr[i].all(), "incomplete slot coverage");
    std::cout << trial << " boots, " << teaches << " instrument reads (256 ninth), "
              << misses << " passive misses, " << hits << " Atlas replies\n"
              << "8 slots x (256 bytes, 112 addresses) marginal coverage, "
              << periods.count() << " SCL periods at 60 MHz\n"
              << "Atlas SDA changes: max delay " << max_delay << ", min setup "
              << min_setup << " clocks. " << tick << " wrapper clocks\n";
}

int main(int argc, char **argv) {
    try {
        check(argc == 2, "expected serial input file");
        std::ifstream file(argv[1]);
        array<std::string, 4> wire;
        for (int i = 0; i < 4; ++i) {
            file >> wire[i];
            check(wire[i].size() == (i ? 18 : 49264) &&
                  wire[i].find_first_not_of("01") == std::string::npos, "bad serial input");
        }
        run(wire);
        chip.final();
    } catch (const std::exception& e) {
        std::cerr << e.what() << " at tick " << tick << ", boot " << trial
                  << " " << (operation ? operation : "input") << " address "
                  << address << " cell " << cell << " low/high " << low << "/" << high << "\n";
        return 1;
    }
}
