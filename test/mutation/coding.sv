// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/1ps
`default_nettype none
module coding;
    `include "checks.svh"
    reg clear = 1, step = 0;
    reg [5:0] cmd = 0;
    reg [7:0] x = 0;
    wire [7:0] crc_byte;
    wire [1:0] symbols;
    wire pair;
    proto_codec dut (
        .clk(clk), .clear(clear), .step(step), .cmd(cmd), .x(x),
        .crc_byte(crc_byte), .symbols(symbols), .pair(pair)
    );
    integer digit, bit_index;
    reg [7:0] high_byte;
    initial begin
        tick;
        clear = 0;
        step = 1;
        // Fixed CRC16 check vector from the Atlas ISA. No feedback model
        // here, just a nonzero seed, ASCII digits and the published answer.
        x = 8'hff;
        cmd = 1;
        tick;
        cmd = 2;
        tick;
        for (digit = 49; digit <= 57; digit = digit+1) begin
            x = digit;
            for (bit_index = 7; bit_index >= 0; bit_index = bit_index-1) begin
                cmd = 24 + bit_index;
                tick;
            end
        end
        step = 0;
        cmd = 4;
        #1 high_byte = crc_byte;
        cmd = 3;
        #1;
        check("crc_vector", {high_byte,crc_byte}, 16'h29b1);

        // LINE_X starts high. Stuffed zero after five ones must transition
        // low, and the next one must hold low. Ignore unused second bits.
        step = 1;
        x = 1;
        cmd = 5;
        tick;
        cmd = 56;
        repeat (4) begin
            #1;
            check("before_stuff", {pair,symbols[1]}, 2'b01);
            tick;
        end
        check("stuff_pair", {pair,symbols}, 3'b110);
        tick;
        check("after_stuff", {pair,symbols[1]}, 2'b00);
        x = 0;
        #1;
        check("zero_toggle", {pair,symbols[1]}, 2'b01);
        $display("PASS");
        $finish(0);
    end
endmodule
`default_nettype wire
