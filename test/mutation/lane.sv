// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/1ps
`default_nettype none
module lane;
    `include "checks.svh"
    reg clear = 1, start = 0;
    reg [6:0] limit = 0, pins = 0;
    reg [15:0] mem [0:255];
    reg [15:0] instruction;
    reg [6:0] prev;
    wire [7:0] addr, result;
    wire read_next, busy, done, stage;
    wire [2:0] fault;
    wire [3:0] oe, drive;

    // Lane A selectors, synchronous one-edge instruction read. An unrequested
    // output goes unknown, so a held instruction must save its successor.
    proto_engine #(.U_MASK(4'h1)) dut (
        .clk(clk), .clear(clear), .park_state(clear), .start(start),
        .count(4'd1), .tx_head(8'h00), .seed_x(8'h00), .deadline_code(limit),
        .cfg(9'd0), .cfg_valid(1'b0), .entry_pc(8'h00),
        .next_row(addr), .read_next(read_next), .instruction(instruction),
        .port_live(1'b0), .slot_value(8'h00), .pins(pins), .prev_pins(prev),
        .u_data(drive), .u_oe(oe), .busy(busy), .stage(stage), .done(done),
        .fault(fault), .result(result)
    );
    always @(posedge clk) begin
        instruction <= read_next ? mem[addr] : 16'hxxxx;
        prev <= pins;
    end

    // Sample event outputs immediately BEFORE the named edge.
    wire [5:0] event_bits = {busy,stage,done,fault};
    localparam [5:0] RUN = 6'h20, END_OK = 6'h28, ILLEGAL = 6'h24;
    task launch;
        begin
            start = 1;
            tick;              // START
            start = 0;
            tick;              // +1
        end
    endtask

    integer i;
    initial begin
        for (i = 0; i < 256; i = i+1) mem[i] = 16'hffff;
        tick;

        // D=8. LDX at 2, DELAY at 3, PSTORE 3 at 8, then at 9.
        clear = 0;
        mem[0] = 16'hc15a;
        mem[1] = 16'h6004;
        mem[2] = 16'hc713;
        launch;
        repeat (6) begin
            check("before_limit", event_bits, RUN);
            tick;
        end
        check("on_limit", event_bits, END_OK);
        tick;
        mem[0] = 16'hc1a7;
        mem[1] = 16'h6005;
        launch;
        repeat (7) begin
            check("through_limit", event_bits, RUN);
            tick;
        end
        check("late_store", event_bits, 6'h25);
        tick;
        check("after_deadline", event_bits, 0);

        // No park between jobs. Read committed state through PLOAD, RX_X, HALT.
        mem[0] = 16'hc703;
        mem[1] = 16'hc013;
        mem[2] = 16'h0000;
        launch;
        repeat (2) tick;
        check("read_complete", event_bits, END_OK);
        check("store_atomic", result, 8'h5a);
        tick;

        // CAP 0 HIGH 1 EDGE 1. A stale high must not consume a bit.
        // Poll ticks 2..65 inclusive. First rising edge is on tick 65.
        limit = 127;
        pins = 1;
        mem[0] = 16'hf130;
        mem[1] = 16'h0000;
        launch;
        tick;
        check("stale_high", event_bits, RUN);
        pins = 0;
        repeat (62) tick;
        pins = 3;
        #1;
        check("last_poll", event_bits, RUN);
        tick;
        pins = 0;
        #1;
        check("edge_complete", event_bits, END_OK);
        check("edge_sample", result, 1);
        tick;

        // Move the same rising edge one tick past the poll budget.
        launch;
        repeat (64) begin
            check("poll_active", event_bits, RUN);
            tick;
        end
        pins = 3;
        #1;
        check("poll_expired", event_bits, 6'h21);
        tick;

        // MODE 3 PP1, matching MASK enables, then low is safe.
        mem[0] = 16'hd780;
        mem[1] = 16'he888;
        mem[2] = 16'he880;
        mem[3] = 16'h0000;
        launch;
        tick;
        check("preset", {oe,drive}, 8'h01);
        tick;
        check("first_drive", {oe,drive}, 8'h11);
        tick;
        check("change_drive", {oe,drive}, 8'h10);
        check("mask_complete", event_bits, END_OK);
        tick;

        // Reorder the writes. A mismatched preset must fault before enable.
        mem[1] = 16'he880;
        launch;
        tick;
        check("wrong_preset", event_bits, ILLEGAL);
        tick;
        check("released", oe, 0);

        // Local MASK 1 with data 3. Stray bit would be electrically masked
        // off, so check fault 4 explicitly rather than looking for pin drift.
        mem[0] = 16'he098;
        launch;
        check("stray_data", event_bits, ILLEGAL);
        tick;
        $display("PASS");
        $finish(0);
    end
endmodule
`default_nettype wire
