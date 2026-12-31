// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/1ps
`default_nettype none
module bridge;
    `include "checks.svh"
    reg clear = 1, done_a = 0, busy_b = 0, allow_b = 0, fault_b = 0;
    reg [15:0] word_a = 0;
    reg [7:0] x_a = 0;
    wire [7:0] value, payload;
    wire launch;
    state_port dut (
        .clk(clk), .clear(clear), .word_a(word_a), .x_a(x_a), .done_a(done_a),
        .busy_b(busy_b), .allow_b(allow_b), .fault_b(fault_b),
        .slot_value(value), .launch_b(launch), .payload_b(payload)
    );

    task send_a;
        input [7:0] data;
        begin
            word_a = 16'hc522;       // SLOT_SEND 2
            x_a = data;
            done_a = 1;
            tick;
            done_a = 0;
            word_a = 16'hc502;       // SLOT_LOAD 2
            #1;
        end
    endtask
    initial begin
        tick;
        clear = 0;
        send_a(8'h31);
        send_a(8'h42);
        send_a(8'hee);
        check("reject_no_store", value, 8'h42);
        word_a = 16'hc530;
        #1;
        check("reject_flag", value, 8'h15);

        // An unrelated SLOT_STORE 1 is not a STATUS_CLEAR.
        word_a = 16'hc511;
        done_a = 1;
        tick;
        done_a = 0;
        word_a = 16'hc530;
        #1;
        check("sticky_reject", value, 8'h15);

        // Launch 31 on the edge that accepts 53 into a previously full pair.
        allow_b = 1;
        #1;
        check("oldest", {launch,payload}, 9'h131);
        send_a(8'h53);
        busy_b = 1;
        check("simultaneous_store", value, 8'h53);
        word_a = 16'hc530;
        #1;
        check("both_pending", value, 8'h17);
        check("second", payload, 8'h42);

        // B fails on A's STATUS_CLEAR. Failure must win and remain sticky
        // when A attempts another send into the full bridge.
        word_a = 16'hc531;
        done_a = 1;
        fault_b = 1;
        tick;
        fault_b = 0;
        busy_b = 0;
        done_a = 0;
        word_a = 16'hc530;
        #1;
        check("fault_wins", value, 8'h19);
        check("launch_blocked", launch, 0);
        send_a(8'hff);
        check("still_full", value, 8'h53);
        check("fault_sticky", launch, 0);
        word_a = 16'hc531;
        done_a = 1;
        tick;
        done_a = 0;
        check("retry_head", {launch,payload}, 9'h142);
        tick;
        busy_b = 1;
        tick;
        busy_b = 0;
        #1;
        check("retry_tail", {launch,payload}, 9'h153);
        tick;
        check("empty", launch, 0);
        $display("PASS");
        $finish(0);
    end
endmodule
`default_nettype wire
