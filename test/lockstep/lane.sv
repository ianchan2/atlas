// SPDX-License-Identifier: Apache-2.0
// One ordinary A lane. No force, deposits or model-supplied fetch addresses.
`timescale 1ns/1ps
`default_nettype none
module lane;
    reg clk = 0, clear, push, pop, paused;
    reg [7:0] data, entry_pc;
    reg [3:0] count;
    reg [6:0] pins, prev_pins, deadline_code;
    reg [8:0] cfg;
    reg cfg_valid;
    wire start, busy, stage, done, read_next, available, failed_head;
    wire [7:0] tx_head, result, working_x, next_row, pc, forward_data;
    wire [2:0] fault, dout;
    wire [3:0] u_data, u_oe;
    reg [15:0] program_mem [0:255];
    reg [15:0] instruction;
    wire [15:0] issue_word;

    proto_queue q (
        .clk(clk), .clear(clear), .count(count), .push(push), .pop(pop),
        .data(data), .paused(paused), .commit(push || pop), .step(1'b0),
        .recover(1'b0), .purge(1'b0), .start(start), .tx_head(tx_head),
        .busy(busy), .stage(stage), .done(done), .fault(fault), .result(result),
        .available(available), .failed_head(failed_head), .forward_data(forward_data)
    );
    proto_engine #(.U_MASK(4'h1)) dut (
        .clk(clk), .clear(clear), .park_state(clear), .start(start), .count(count),
        .tx_head(tx_head), .seed_x(8'h00), .working_x(working_x),
        .deadline_code(deadline_code), .cfg(cfg), .cfg_valid(cfg_valid),
        .entry_pc(entry_pc), .pc(pc), .next_row(next_row), .read_next(read_next),
        .instruction(instruction), .issue_word(issue_word), .port_live(1'b0),
        .slot_value(8'h00), .pins(pins), .prev_pins(prev_pins), .dout(dout),
        .u_data(u_data), .u_oe(u_oe), .busy(busy), .stage(stage),
        .done(done), .fault(fault), .result(result)
    );
    // Poison the output after each idle read cycle, including long holds.
    always @(posedge clk) begin
        instruction <= read_next ? program_mem[next_row] : 16'hxxxx;
        prev_pins <= pins;
    end

    integer vectors, trace, jobs, j, i, ticks, drains;
    reg [5:0] events;
    reg [16:0] attempted;
    task cycle;
        input observe;
        begin
            #4;
            events = {start, stage, done, fault};
            attempted = busy && dut.issue ? {1'b1, issue_word} : 17'd0;
            clk = 1;
            #4;
            if (observe) begin
                $fdisplay(trace, "%h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h",
                    events, attempted, busy, pc, dut.tx, result, working_x,
                    dut.payload, dut.bytes_left, dut.stamp, dout, u_data, u_oe,
                    dut.codec.crc, dut.codec.poly, dut.codec.line, dut.codec.ones,
                    q.tx_used, q.staged, q.rx_used, q.stopped,
                    {failed_head, available, (failed_head || available) ? forward_data : 8'h00},
                    {dut.private_bytes[7], dut.private_bytes[6], dut.private_bytes[5],
                     dut.private_bytes[4], dut.private_bytes[3], dut.private_bytes[2],
                     dut.private_bytes[1], dut.private_bytes[0]});
            end else begin
                // Each paused setup edge either clears/idles or queues one byte.
                if ({busy, q.stopped, q.staged, q.rx_used, u_oe} !== 13'd0 ||
                    dout !== 3'd1 || q.tx_used !== (push ? i+1 : 0))
                    $fatal(1, "job %0d setup", j);
            end
            clk = 0;
        end
    endtask

    initial begin
        vectors = $fopen("vectors", "r");
        trace = $fopen("trace", "w");
        if (!vectors || !trace || $fscanf(vectors, "%d", jobs) != 1) $fatal(1, "files");
        for (j = 0; j < jobs; j = j+1) begin
            if ($fscanf(vectors, "%d %d %d %d %d %d %d %d",
                clear, count, entry_pc, cfg_valid, cfg, deadline_code, ticks, drains) != 8)
                $fatal(1, "job");
            paused = 1;
            push = 0;
            pop = 0;
            pins = 0;
            cycle(0);
            clear = 0;
            for (i = 0; i < 256; i = i+1)
                if ($fscanf(vectors, "%h", program_mem[i]) != 1) $fatal(1, "memory");
            push = 1;
            for (i = 0; i < count; i = i+1) begin
                if ($fscanf(vectors, "%h", data) != 1) $fatal(1, "payload");
                cycle(0);
            end
            push = 0;
            paused = 0;
            for (i = 0; i < ticks; i = i+1) begin
                if ($fscanf(vectors, "%h", pins) != 1) $fatal(1, "pins");
                cycle(1);
            end
            paused = 1;
            pop = 1;
            repeat (drains) cycle(1);
        end
        $fclose(trace);
        $fclose(vectors);
        $finish(0);
    end
endmodule
`default_nettype wire
